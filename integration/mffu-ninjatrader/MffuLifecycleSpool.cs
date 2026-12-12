// Durable readback-only NinjaTrader event outbox. This file has no NinjaTrader API dependency.
using System;
using System.Collections.Generic;
using System.IO;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using System.Xml;
using System.Runtime.Serialization.Json;

namespace NinjaTrader.NinjaScript.AddOns
{
    internal sealed class MffuLifecycleSpool : IDisposable
    {
        internal sealed class OwnerLease : IDisposable
        {
            private readonly string lockPath;
            private FileStream stream;

            internal OwnerLease(string ownerLockPath, FileStream ownerLockStream)
            {
                lockPath = ownerLockPath;
                stream = ownerLockStream;
            }

            internal string LockPath { get { return lockPath; } }

            public void Dispose()
            {
                FileStream current = stream;
                stream = null;
                if (current != null) current.Dispose();
            }
        }

        internal sealed class PendingEvent
        {
            internal long Sequence;
            internal string EventId;
            internal string Json;
        }

        private const int DefaultMaxEvents = 512;
        private const long DefaultMaxBytes = 8L * 1024L * 1024L;
        private static readonly Regex SimpleEventIdPattern = new Regex("^[A-Za-z0-9_-]{1,128}$", RegexOptions.CultureInvariant);
        private readonly object gate = new object();
        private readonly string path;
        private readonly string endpoint;
        private readonly string bindingId;
        private readonly int maxEvents;
        private readonly long maxBytes;
        private readonly OwnerLease ownerLease;
        private readonly List<PendingEvent> pending = new List<PendingEvent>();
        private long nextSequence = 1;
        private bool faulted;
        private bool disposed;
        private bool hasAcknowledgedRecord;

        internal MffuLifecycleSpool(string directory, string loopbackEndpoint, string readbackBindingId,
            int eventLimit = DefaultMaxEvents, long byteLimit = DefaultMaxBytes, OwnerLease preacquiredLease = null)
        {
            OwnerLease lease = preacquiredLease;
            try
            {
                if (String.IsNullOrWhiteSpace(directory)) throw new ArgumentException("Spool directory is required.", "directory");
                if (String.IsNullOrWhiteSpace(loopbackEndpoint)) throw new ArgumentException("Loopback endpoint is required.", "loopbackEndpoint");
                if (String.IsNullOrWhiteSpace(readbackBindingId) ||
                    !Regex.IsMatch(readbackBindingId, "^mffu-readback-v1:[0-9a-f]{64}$", RegexOptions.CultureInvariant))
                    throw new InvalidDataException("A versioned server-issued MFFU readback binding is required.");
                if (eventLimit < 1 || byteLimit < 1024) throw new ArgumentOutOfRangeException("eventLimit");

                endpoint = NormalizeEndpoint(loopbackEndpoint);
                bindingId = readbackBindingId;
                maxEvents = eventLimit;
                maxBytes = byteLimit;
                directory = Path.GetFullPath(directory);
                EnsurePrivateDirectory(directory);
                path = Path.Combine(directory, "lifecycle-outbox.log");
                string lockPath = path + ".owner.lock";
                if (lease == null) lease = AcquireOwnerLease(directory);
                if (!String.Equals(lease.LockPath, lockPath, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("MFFU lifecycle owner lease belongs to a different spool directory.");
                ownerLease = lease;
                EnsureRegularFile(path);
                LoadOrCreate();
            }
            catch
            {
                if (lease != null) lease.Dispose();
                throw;
            }
        }

        internal static OwnerLease AcquireOwnerLease(string directory)
        {
            if (String.IsNullOrWhiteSpace(directory)) throw new ArgumentException("Spool directory is required.", "directory");
            string canonicalDirectory = Path.GetFullPath(directory);
            EnsurePrivateDirectory(canonicalDirectory);
            string lockPath = Path.Combine(canonicalDirectory, "lifecycle-outbox.log.owner.lock");
            EnsureRegularFile(lockPath);
            FileStream stream = new FileStream(lockPath, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None,
                1, FileOptions.WriteThrough);
            try
            {
                EnsureRegularFile(lockPath);
                return new OwnerLease(lockPath, stream);
            }
            catch
            {
                stream.Dispose();
                throw;
            }
        }

        internal static MffuLifecycleSpool CreateAfterPairing(string directory, string loopbackEndpoint,
            string readbackBindingId, OwnerLease preacquiredLease, Action consumePairCode)
        {
            MffuLifecycleSpool spool = new MffuLifecycleSpool(directory, loopbackEndpoint, readbackBindingId,
                preacquiredLease: preacquiredLease);
            try
            {
                if (consumePairCode == null) throw new ArgumentNullException("consumePairCode");
                consumePairCode();
                return spool;
            }
            catch
            {
                spool.Dispose();
                throw;
            }
        }

        internal static string DefaultDirectory
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ICARUS", "MffuLifecycleSpool"); }
        }

        internal int PendingCount
        {
            get { lock (gate) { EnsureHealthy(); return pending.Count; } }
        }

        internal void Enqueue(string json)
        {
            lock (gate)
            {
                EnsureHealthy();
                string eventId = ExtractEventId(json);
                if (pending.Count >= maxEvents)
                {
                    faulted = true;
                    throw new IOException("MFFU lifecycle spool capacity reached; no event was dropped.");
                }
                foreach (PendingEvent existing in pending)
                    if (String.Equals(existing.EventId, eventId, StringComparison.Ordinal))
                        throw new InvalidDataException("MFFU lifecycle spool contains a duplicate pending event ID.");
                byte[] payload = new UTF8Encoding(false, true).GetBytes(json);
                long sequence = nextSequence;
                string line = EventRecord(sequence, eventId, payload);
                try
                {
                    long reservedAckBytes = 0;
                    foreach (PendingEvent row in pending)
                        reservedAckBytes += RecordBytes(AckRecord(row.Sequence, row.EventId));
                    reservedAckBytes += RecordBytes(AckRecord(sequence, eventId));
                    long currentBytes = File.Exists(path) ? new FileInfo(path).Length : 0;
                    if (currentBytes + RecordBytes(line) + reservedAckBytes > maxBytes)
                    {
                        faulted = true;
                        throw new IOException("MFFU lifecycle spool capacity cannot safely reserve durable acknowledgements; no event was dropped.");
                    }
                    AppendDurably(line);
                    pending.Add(new PendingEvent { Sequence = sequence, EventId = eventId, Json = json });
                    nextSequence++;
                }
                catch
                {
                    faulted = true;
                    throw;
                }
            }
        }

        internal PendingEvent Peek()
        {
            lock (gate)
            {
                EnsureHealthy();
                return pending.Count == 0 ? null : new PendingEvent {
                    Sequence = pending[0].Sequence, EventId = pending[0].EventId, Json = pending[0].Json };
            }
        }

        internal void Acknowledge(string eventId, string responseJson)
        {
            lock (gate)
            {
                EnsureHealthy();
                if (pending.Count == 0 || !String.Equals(pending[0].EventId, eventId, StringComparison.Ordinal))
                {
                    faulted = true;
                    throw new InvalidDataException("MFFU lifecycle spool acknowledgement is not for its FIFO head.");
                }
                if (!AcknowledgementMatches(responseJson, eventId))
                {
                    faulted = true;
                    throw new InvalidDataException("MFFU lifecycle event was not acknowledged with its exact event ID and readback-only authority.");
                }
                string line = AckRecord(pending[0].Sequence, eventId);
                try
                {
                    AppendDurably(line);
                    pending.RemoveAt(0);
                    CompactAcknowledgedPrefix();
                }
                catch
                {
                    faulted = true;
                    throw;
                }
            }
        }

        internal static bool AcknowledgementMatches(string responseJson, string eventId)
        {
            if (String.IsNullOrEmpty(responseJson) || String.IsNullOrEmpty(eventId)) return false;
            try
            {
                if (!JsonSyntaxReader.IsObject(responseJson)) return false;
                byte[] bytes = new UTF8Encoding(false, true).GetBytes(responseJson);
                XmlDocument document = new XmlDocument();
                using (XmlDictionaryReader reader = JsonReaderWriterFactory.CreateJsonReader(bytes, XmlDictionaryReaderQuotas.Max))
                    document.Load(reader);
                XmlElement root = document.DocumentElement;
                if (root == null || root.GetAttribute("type") != "object" || !HasUniqueProperties(root)) return false;
                XmlElement id = UniqueProperty(root, "event_id");
                XmlElement acceptedNode = UniqueProperty(root, "accepted");
                XmlElement duplicateNode = UniqueProperty(root, "duplicate");
                XmlElement authority = UniqueProperty(root, "execution_authorized");
                if (id == null || acceptedNode == null || duplicateNode == null || authority == null ||
                    id.GetAttribute("type") != "string" ||
                    acceptedNode.GetAttribute("type") != "boolean" ||
                    duplicateNode.GetAttribute("type") != "boolean" ||
                    authority.GetAttribute("type") != "boolean") return false;
                bool accepted;
                bool duplicate;
                bool authorized;
                if (!Boolean.TryParse(acceptedNode.InnerText, out accepted) ||
                    !Boolean.TryParse(duplicateNode.InnerText, out duplicate) ||
                    !Boolean.TryParse(authority.InnerText, out authorized)) return false;
                return String.Equals(id.InnerText, eventId, StringComparison.Ordinal) &&
                    !authorized && (accepted ^ duplicate);
            }
            catch
            {
                return false;
            }
        }

        private static XmlElement UniqueProperty(XmlElement parent, string name)
        {
            XmlElement result = null;
            foreach (XmlNode node in parent.ChildNodes)
            {
                XmlElement property = node as XmlElement;
                if (property == null || !String.Equals(property.LocalName, name, StringComparison.Ordinal)) continue;
                if (result != null) return null;
                result = property;
            }
            return result;
        }

        private static bool HasUniqueProperties(XmlElement parent)
        {
            var names = new HashSet<string>(StringComparer.Ordinal);
            foreach (XmlNode node in parent.ChildNodes)
            {
                XmlElement property = node as XmlElement;
                if (property == null || !names.Add(property.LocalName)) return false;
            }
            return true;
        }

        private sealed class JsonSyntaxReader
        {
            private readonly string text;
            private int index;

            private JsonSyntaxReader(string value) { text = value; }

            internal static bool IsObject(string value)
            {
                try
                {
                    var reader = new JsonSyntaxReader(value);
                    reader.SkipWhitespace();
                    if (reader.index >= reader.text.Length || reader.text[reader.index] != '{') return false;
                    reader.ReadValue(0);
                    reader.SkipWhitespace();
                    return reader.index == reader.text.Length;
                }
                catch { return false; }
            }

            private void ReadValue(int depth)
            {
                if (depth > 128) throw new FormatException();
                SkipWhitespace();
                if (index >= text.Length) throw new FormatException();
                char value = text[index];
                if (value == '{') { ReadObject(depth + 1); return; }
                if (value == '[') { ReadArray(depth + 1); return; }
                if (value == '"') { ReadString(); return; }
                if (value == 't') { ReadLiteral("true"); return; }
                if (value == 'f') { ReadLiteral("false"); return; }
                if (value == 'n') { ReadLiteral("null"); return; }
                ReadNumber();
            }

            private void ReadObject(int depth)
            {
                index++;
                SkipWhitespace();
                if (Take('}')) return;
                while (true)
                {
                    SkipWhitespace(); ReadString(); SkipWhitespace(); Require(':');
                    ReadValue(depth); SkipWhitespace();
                    if (Take('}')) return;
                    Require(',');
                }
            }

            private void ReadArray(int depth)
            {
                index++;
                SkipWhitespace();
                if (Take(']')) return;
                while (true)
                {
                    ReadValue(depth); SkipWhitespace();
                    if (Take(']')) return;
                    Require(',');
                }
            }

            private void ReadString()
            {
                Require('"');
                while (index < text.Length)
                {
                    char value = text[index++];
                    if (value == '"') return;
                    if (value < 0x20) throw new FormatException();
                    if (value != '\\') continue;
                    if (index >= text.Length) throw new FormatException();
                    char escape = text[index++];
                    if (escape == '"' || escape == '\\' || escape == '/' || escape == 'b' || escape == 'f' || escape == 'n' || escape == 'r' || escape == 't') continue;
                    if (escape != 'u' || index + 4 > text.Length) throw new FormatException();
                    for (int digit = 0; digit < 4; digit++)
                        if (!Uri.IsHexDigit(text[index++])) throw new FormatException();
                }
                throw new FormatException();
            }

            private void ReadNumber()
            {
                if (Take('-') && index >= text.Length) throw new FormatException();
                if (Take('0'))
                {
                    if (index < text.Length && Char.IsDigit(text[index])) throw new FormatException();
                }
                else
                {
                    if (index >= text.Length || text[index] < '1' || text[index] > '9') throw new FormatException();
                    while (index < text.Length && text[index] >= '0' && text[index] <= '9') index++;
                }
                if (Take('.'))
                {
                    int start = index;
                    while (index < text.Length && text[index] >= '0' && text[index] <= '9') index++;
                    if (index == start) throw new FormatException();
                }
                if (Take('e') || Take('E'))
                {
                    if (!Take('+')) Take('-');
                    int start = index;
                    while (index < text.Length && text[index] >= '0' && text[index] <= '9') index++;
                    if (index == start) throw new FormatException();
                }
            }

            private void ReadLiteral(string literal)
            {
                if (index + literal.Length > text.Length || String.CompareOrdinal(text, index, literal, 0, literal.Length) != 0)
                    throw new FormatException();
                index += literal.Length;
            }

            private void SkipWhitespace()
            {
                while (index < text.Length && (text[index] == ' ' || text[index] == '\t' || text[index] == '\r' || text[index] == '\n')) index++;
            }

            private bool Take(char expected)
            {
                if (index >= text.Length || text[index] != expected) return false;
                index++;
                return true;
            }

            private void Require(char expected)
            {
                if (!Take(expected)) throw new FormatException();
            }
        }

        private static string NormalizeEndpoint(string value)
        {
            Uri uri;
            if (!Uri.TryCreate(value, UriKind.Absolute, out uri) ||
                !String.Equals(uri.Scheme, Uri.UriSchemeHttp, StringComparison.OrdinalIgnoreCase) ||
                !uri.IsLoopback || !String.IsNullOrEmpty(uri.UserInfo) || uri.AbsolutePath != "/" ||
                !String.IsNullOrEmpty(uri.Query) || !String.IsNullOrEmpty(uri.Fragment) ||
                (uri.Host != "localhost" && uri.Host != "127.0.0.1"))
                throw new InvalidDataException("MFFU lifecycle spool accepts only an HTTP loopback endpoint.");
            return uri.GetLeftPart(UriPartial.Authority);
        }

        internal static string ExtractEventId(string json)
        {
            if (String.IsNullOrWhiteSpace(json)) throw new InvalidDataException("MFFU lifecycle event JSON is empty.");
            if (!JsonSyntaxReader.IsObject(json)) throw new InvalidDataException("MFFU lifecycle event must be a valid JSON object.");
            XmlDocument document = new XmlDocument();
            using (XmlDictionaryReader reader = JsonReaderWriterFactory.CreateJsonReader(
                new UTF8Encoding(false, true).GetBytes(json), XmlDictionaryReaderQuotas.Max))
                document.Load(reader);
            XmlElement root = document.DocumentElement;
            XmlElement id = root == null || root.GetAttribute("type") != "object" || !HasUniqueProperties(root)
                ? null : UniqueProperty(root, "event_id");
            if (id == null || id.GetAttribute("type") != "string" || !SimpleEventIdPattern.IsMatch(id.InnerText))
                throw new InvalidDataException("MFFU lifecycle event must contain one simple top-level event_id.");
            return id.InnerText;
        }

        private void LoadOrCreate()
        {
            lock (gate)
            {
                if (!File.Exists(path))
                {
                    try { AppendDurably(HeaderRecord()); }
                    catch { faulted = true; throw; }
                    return;
                }
                try
                {
                    byte[] bytes = File.ReadAllBytes(path);
                    if (bytes.LongLength > maxBytes) throw new InvalidDataException("MFFU lifecycle spool exceeds its configured byte limit.");
                    int lastLineEnd = Array.LastIndexOf(bytes, (byte)'\n');
                    if (lastLineEnd < 0) throw new InvalidDataException("MFFU lifecycle spool has no complete header record.");
                    if (lastLineEnd != bytes.Length - 1)
                    {
                        // Only an unterminated final append is recoverable. It was never acknowledged.
                        using (var stream = new FileStream(path, FileMode.Open, FileAccess.Write, FileShare.Read))
                        { stream.SetLength(lastLineEnd + 1L); stream.Flush(true); }
                        Array.Resize(ref bytes, lastLineEnd + 1);
                    }
                    string text = new UTF8Encoding(false, true).GetString(bytes);
                    string[] lines = text.Split(new[] { '\n' }, StringSplitOptions.RemoveEmptyEntries);
                    if (lines.Length == 0) throw new InvalidDataException("MFFU lifecycle spool is empty.");
                    ParseHeader(lines[0]);
                    for (int i = 1; i < lines.Length; i++) ParseRecord(lines[i]);
                    if (pending.Count > maxEvents) throw new InvalidDataException("MFFU lifecycle spool exceeds its configured event limit.");
                    CleanupOrphanCompactions();
                    if (hasAcknowledgedRecord) CompactAcknowledgedPrefix();
                    EnsurePendingAcknowledgementCapacity();
                }
                catch
                {
                    faulted = true;
                    throw;
                }
            }
        }

        private string HeaderRecord()
        {
            string payload = Convert.ToBase64String(new UTF8Encoding(false, true).GetBytes(endpoint + "\n" + bindingId));
            return SignedRecord("H", "0", payload);
        }

        private static string EventRecord(long sequence, string eventId, byte[] payload)
        {
            string encoded = Convert.ToBase64String(payload);
            return SignedRecord("E", sequence.ToString(System.Globalization.CultureInfo.InvariantCulture), encoded);
        }

        private static string AckRecord(long sequence, string eventId)
        {
            return SignedRecord("A", sequence.ToString(System.Globalization.CultureInfo.InvariantCulture),
                Convert.ToBase64String(new UTF8Encoding(false, true).GetBytes(eventId)));
        }

        private static string SignedRecord(string kind, string sequence, string payload)
        {
            string prefix = kind + "|" + sequence + "|" + payload;
            return prefix + "|" + Hash(Encoding.ASCII.GetBytes(prefix));
        }

        private void ParseHeader(string line)
        {
            string[] fields = line.Split('|');
            if (fields.Length != 4 || fields[0] != "H" || fields[1] != "0" || !ValidSignature(fields))
                throw new InvalidDataException("MFFU lifecycle spool header is corrupt.");
            string binding = new UTF8Encoding(false, true).GetString(Convert.FromBase64String(fields[2]));
            string expected = endpoint + "\n" + bindingId;
            if (!String.Equals(binding, expected, StringComparison.Ordinal))
                throw new InvalidDataException("MFFU lifecycle spool belongs to a different endpoint or account/profile binding; existing data was preserved.");
        }

        private void ParseRecord(string line)
        {
            string[] fields = line.Split('|');
            if (fields.Length != 4 || !ValidSignature(fields)) throw new InvalidDataException("MFFU lifecycle spool record checksum is invalid.");
            long sequence;
            if (!Int64.TryParse(fields[1], out sequence) || sequence < 1) throw new InvalidDataException("MFFU lifecycle spool sequence is invalid.");
            if (fields[0] == "E")
            {
                if (pending.Count >= maxEvents) throw new InvalidDataException("MFFU lifecycle spool event limit was exceeded.");
                byte[] payload = Convert.FromBase64String(fields[2]);
                string json = new UTF8Encoding(false, true).GetString(payload);
                string eventId = ExtractEventId(json);
                if (sequence < nextSequence) throw new InvalidDataException("MFFU lifecycle spool event order regressed.");
                foreach (PendingEvent existing in pending)
                    if (String.Equals(existing.EventId, eventId, StringComparison.Ordinal))
                        throw new InvalidDataException("MFFU lifecycle spool repeats a pending event ID.");
                pending.Add(new PendingEvent { Sequence = sequence, EventId = eventId, Json = json });
                nextSequence = sequence + 1;
                return;
            }
            if (fields[0] == "A")
            {
                if (pending.Count == 0 || pending[0].Sequence != sequence)
                    throw new InvalidDataException("MFFU lifecycle spool acknowledgement is not the FIFO head.");
                string eventId = new UTF8Encoding(false, true).GetString(Convert.FromBase64String(fields[2]));
                if (!String.Equals(pending[0].EventId, eventId, StringComparison.Ordinal))
                    throw new InvalidDataException("MFFU lifecycle spool acknowledgement event ID does not match its event.");
                pending.RemoveAt(0);
                hasAcknowledgedRecord = true;
                return;
            }
            throw new InvalidDataException("MFFU lifecycle spool record type is unknown.");
        }

        private static bool ValidSignature(string[] fields)
        {
            string prefix = fields[0] + "|" + fields[1] + "|" + fields[2];
            return String.Equals(fields[3], Hash(Encoding.ASCII.GetBytes(prefix)), StringComparison.OrdinalIgnoreCase);
        }

        private void AppendDurably(string line)
        {
            byte[] bytes = Encoding.ASCII.GetBytes(line + "\n");
            FileInfo info = new FileInfo(path);
            if (info.Exists && info.Length + bytes.LongLength > maxBytes)
                throw new IOException("MFFU lifecycle spool byte limit reached; no event was dropped.");
            EnsureRegularFile(path);
            using (var stream = new FileStream(path, FileMode.Append, FileAccess.Write, FileShare.Read, 4096, FileOptions.WriteThrough))
            { stream.Write(bytes, 0, bytes.Length); stream.Flush(true); }
        }

        private static long RecordBytes(string record)
        {
            return Encoding.ASCII.GetByteCount(record) + 1L;
        }

        private void CompactAcknowledgedPrefix()
        {
            string temporary = path + ".compact-" + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                byte[] expectedBytes;
                using (var staged = new MemoryStream())
                {
                    WriteLine(staged, HeaderRecord());
                    foreach (PendingEvent row in pending) WriteLine(staged, EventRecord(row.Sequence, row.EventId, new UTF8Encoding(false, true).GetBytes(row.Json)));
                    expectedBytes = staged.ToArray();
                }
                using (var stream = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None, 4096, FileOptions.WriteThrough))
                {
                    stream.Write(expectedBytes, 0, expectedBytes.Length);
                    stream.Flush(true);
                }
                EnsureRegularFile(temporary);
                byte[] stagedBytes = File.ReadAllBytes(temporary);
                if (!String.Equals(Hash(expectedBytes), Hash(stagedBytes), StringComparison.Ordinal))
                    throw new IOException("MFFU lifecycle spool compaction did not verify before replacement.");
                EnsureRegularFile(path);
                File.Replace(temporary, path, null);
            }
            finally
            {
                if (File.Exists(temporary)) File.Delete(temporary);
            }
        }

        private void EnsurePendingAcknowledgementCapacity()
        {
            long requiredBytes = File.Exists(path) ? new FileInfo(path).Length : 0;
            foreach (PendingEvent row in pending)
                requiredBytes += RecordBytes(AckRecord(row.Sequence, row.EventId));
            if (requiredBytes > maxBytes)
                throw new InvalidDataException("MFFU lifecycle spool has pending events without bounded ACK capacity; existing data is preserved and readback is blocked before replay.");
        }

        private void CleanupOrphanCompactions()
        {
            string directory = Path.GetDirectoryName(path);
            foreach (string temporary in Directory.GetFiles(directory, Path.GetFileName(path) + ".compact-*.tmp"))
            {
                EnsureRegularFile(temporary);
                File.Delete(temporary);
            }
        }

        private static void WriteLine(Stream stream, string line)
        {
            byte[] bytes = Encoding.ASCII.GetBytes(line + "\n");
            stream.Write(bytes, 0, bytes.Length);
        }

        private static string Hash(byte[] bytes)
        {
            using (SHA256 sha = SHA256.Create())
            {
                byte[] digest = sha.ComputeHash(bytes);
                var builder = new StringBuilder(digest.Length * 2);
                foreach (byte value in digest) builder.Append(value.ToString("x2", System.Globalization.CultureInfo.InvariantCulture));
                return builder.ToString();
            }
        }

        private static void EnsureRegularFile(string file)
        {
            if (!File.Exists(file)) return;
            if ((File.GetAttributes(file) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("MFFU lifecycle spool may not be a reparse point.");
            VerifyPrivateFile(file);
        }

        private static void VerifyPrivateFile(string file)
        {
            WindowsIdentity identity = WindowsIdentity.GetCurrent();
            if (identity == null || identity.User == null) throw new IOException("Current Windows user identity is unavailable for spool ACL.");
            FileSecurity security = new FileInfo(file).GetAccessControl();
            if (!identity.User.Equals(security.GetOwner(typeof(SecurityIdentifier))))
                throw new IOException("MFFU lifecycle spool file owner is not the current user.");
            AuthorizationRuleCollection rules = security.GetAccessRules(true, true, typeof(SecurityIdentifier));
            bool currentUserFullControl = false;
            foreach (FileSystemAccessRule rule in rules)
            {
                if (rule.AccessControlType == AccessControlType.Allow && !identity.User.Equals(rule.IdentityReference))
                    throw new IOException("MFFU lifecycle spool file grants access to another identity.");
                if (rule.AccessControlType == AccessControlType.Allow && identity.User.Equals(rule.IdentityReference) &&
                    (rule.FileSystemRights & FileSystemRights.FullControl) == FileSystemRights.FullControl)
                    currentUserFullControl = true;
            }
            if (!currentUserFullControl) throw new IOException("MFFU lifecycle spool file ACL lacks current-user full control.");
        }

        private static void EnsurePrivateDirectory(string directory)
        {
            Directory.CreateDirectory(directory);
            string current = Path.GetFullPath(directory);
            while (!String.IsNullOrEmpty(current))
            {
                if (Directory.Exists(current) && (File.GetAttributes(current) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("MFFU lifecycle spool path may not contain a reparse point.");
                string parent = Path.GetDirectoryName(current);
                if (String.IsNullOrEmpty(parent) || String.Equals(parent, current, StringComparison.OrdinalIgnoreCase)) break;
                current = parent;
            }
            var info = new DirectoryInfo(directory);
            WindowsIdentity identity = WindowsIdentity.GetCurrent();
            if (identity == null || identity.User == null) throw new IOException("Current Windows user identity is unavailable for spool ACL.");
            var security = new DirectorySecurity();
            security.SetAccessRuleProtection(true, false);
            security.SetOwner(identity.User);
            security.AddAccessRule(new FileSystemAccessRule(identity.User, FileSystemRights.FullControl,
                InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit, PropagationFlags.None, AccessControlType.Allow));
            info.SetAccessControl(security);
            DirectorySecurity verified = info.GetAccessControl(AccessControlSections.Access | AccessControlSections.Owner);
            if (!verified.AreAccessRulesProtected || !identity.User.Equals(verified.GetOwner(typeof(SecurityIdentifier))))
                throw new IOException("MFFU lifecycle spool directory ACL did not verify.");
            AuthorizationRuleCollection rules = verified.GetAccessRules(true, true, typeof(SecurityIdentifier));
            bool currentUserFullControl = false;
            foreach (FileSystemAccessRule rule in rules)
            {
                if (rule.AccessControlType == AccessControlType.Allow && !identity.User.Equals(rule.IdentityReference))
                    throw new IOException("MFFU lifecycle spool directory ACL grants access to another identity.");
                if (rule.AccessControlType == AccessControlType.Allow && identity.User.Equals(rule.IdentityReference) &&
                    (rule.FileSystemRights & FileSystemRights.FullControl) == FileSystemRights.FullControl)
                    currentUserFullControl = true;
            }
            if (!currentUserFullControl) throw new IOException("MFFU lifecycle spool directory ACL lacks current-user full control.");
        }

        private void EnsureHealthy()
        {
            if (disposed) throw new ObjectDisposedException("MffuLifecycleSpool");
            if (faulted) throw new IOException("MFFU lifecycle spool is faulted; readback stopped without dropping pending events.");
        }

        public void Dispose()
        {
            lock (gate)
            {
                if (disposed) return;
                disposed = true;
                ownerLease.Dispose();
            }
        }
    }
}
