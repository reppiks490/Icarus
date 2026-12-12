using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;

namespace NinjaTrader.NinjaScript.AddOns.Tests
{
    public static class MffuLifecycleSpoolTests
    {
        private const string Endpoint = "http://127.0.0.1:8791";
        private const string Binding = "mffu-readback-v2:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

        public static string RunAll()
        {
            int passed = 0;
            Run("durable_fifo_restart_and_exact_payload", DurableFifoRestartAndExactPayload, ref passed);
            Run("server_accepted_before_local_ack_retries_same_id", AcceptedBeforeAckRetriesSameId, ref passed);
            Run("crash_before_replace_keeps_ack_and_unacked_suffix", CrashBeforeReplaceKeepsUnackedSuffix, ref passed);
            Run("acknowledgment_requires_exact_id_and_readback_authority", AcknowledgmentRequiresExactId, ref passed);
            Run("profile_binding_rejection_does_not_acknowledge_pending_event", ProfileBindingRejectionDoesNotAcknowledge, ref passed);
            Run("mismatched_ack_faults_without_dropping_pending_event", MismatchedAckFaultsWithoutDrop, ref passed);
            Run("torn_final_record_is_truncated_without_dropping_prior_event", TornTailRecovery, ref passed);
            Run("interior_corruption_fails_closed_and_preserves_file", InteriorCorruptionFailsClosed, ref passed);
            Run("binding_mismatch_fails_closed_and_preserves_file", BindingMismatchFailsClosed, ref passed);
            Run("capacity_and_write_failure_never_evict_pending_event", CapacityAndWriteFailure, ref passed);
            Run("spool_rejects_broad_acls_and_redirected_paths", PrivateSpoolPaths, ref passed);
            Run("legacy_pending_spool_without_ack_reserve_fails_before_replay", LegacyPendingSpoolWithoutAckReserve, ref passed);
            Run("only_one_spool_owner_per_directory", OnlyOneSpoolOwnerPerDirectory, ref passed);
            Run("preacquired_lease_released_on_early_validation_failure", PreacquiredLeaseReleasedOnEarlyValidationFailure, ref passed);
            Run("pair_code_persistence_failure_disposes_ready_spool", PairCodePersistenceFailureDisposesReadySpool, ref passed);
            return passed.ToString() + " durable spool tests passed";
        }

        public static string RunBridgeResponses(string fixtureDirectory)
        {
            string payload = File.ReadAllText(Path.Combine(fixtureDirectory, "event.json"));
            string nextPayload = File.ReadAllText(Path.Combine(fixtureDirectory, "next-event.json"));
            string eventId = MffuLifecycleSpool.ExtractEventId(payload);
            string nextId = MffuLifecycleSpool.ExtractEventId(nextPayload);
            string nextAccepted = File.ReadAllText(Path.Combine(fixtureDirectory, "next-accepted.json"));
            foreach (string name in new[] { "accepted", "duplicate" })
            {
                string response = File.ReadAllText(Path.Combine(fixtureDirectory, name + ".json"));
                WithDirectory(delegate(string directory)
                {
                    using (var spool = NewSpool(directory))
                    {
                        spool.Enqueue(payload);
                        spool.Enqueue(nextPayload);
                        spool.Acknowledge(eventId, response);
                        Equal(nextPayload, spool.Peek().Json, "actual bridge " + name + " must acknowledge only its FIFO head");
                        spool.Acknowledge(nextId, nextAccepted);
                        Equal(0, spool.PendingCount, "actual bridge responses must drain the FIFO");
                    }
                    using (var recovered = NewSpool(directory))
                        Equal(0, recovered.PendingCount, "actual bridge acknowledgment must survive restart");
                });
            }
            foreach (string name in new[] { "malformed", "profile-mismatch", "profile-unavailable" })
            {
                string response = File.ReadAllText(Path.Combine(fixtureDirectory, name + ".json"));
                string rejectedPayload = name == "profile-unavailable"
                    ? File.ReadAllText(Path.Combine(fixtureDirectory, "profile-unavailable-event.json"))
                    : payload;
                string rejectedId = MffuLifecycleSpool.ExtractEventId(rejectedPayload);
                False(MffuLifecycleSpool.AcknowledgementMatches(response, rejectedId), "actual bridge " + name + " must not acknowledge");
                WithDirectory(delegate(string directory)
                {
                    string path = Path.Combine(directory, "lifecycle-outbox.log");
                    byte[] before;
                    using (var spool = NewSpool(directory))
                    {
                        spool.Enqueue(rejectedPayload);
                        spool.Enqueue(nextPayload);
                        before = File.ReadAllBytes(path);
                        Throws<InvalidDataException>(delegate { spool.Acknowledge(rejectedId, response); }, "actual bridge " + name + " must fault without draining");
                    }
                    BytesEqual(before, File.ReadAllBytes(path), "actual bridge " + name + " must preserve exact pending bytes");
                    using (var recovered = NewSpool(directory))
                    {
                        Equal(2, recovered.PendingCount, "rejected acknowledgment must preserve pending events");
                        Equal(rejectedPayload, recovered.Peek().Json, "rejected acknowledgment must preserve the exact FIFO head");
                    }
                });
            }
            return "actual bridge lifecycle responses passed";
        }

        private static void DurableFifoRestartAndExactPayload()
        {
            WithDirectory(delegate(string directory)
            {
                string first = Event("event-1", "MNQ 06-27");
                string second = Event("event-2", "MES 06-27");
                using (var spool = NewSpool(directory)) { spool.Enqueue(first); spool.Enqueue(second); }
                using (var recovered = NewSpool(directory))
                {
                    Equal(first, recovered.Peek().Json, "first FIFO payload must survive restart byte-for-byte");
                    recovered.Acknowledge("event-1", Ack("event-1", true, false));
                    Equal(second, recovered.Peek().Json, "next event must follow the acknowledged FIFO head");
                    recovered.Acknowledge("event-2", Ack("event-2", false, true));
                    Equal(0, recovered.PendingCount, "acknowledged spool should be empty");
                }
                using (var empty = NewSpool(directory)) Equal(0, empty.PendingCount, "acknowledgment compaction should survive restart");
            });
        }

        private static void AcceptedBeforeAckRetriesSameId()
        {
            WithDirectory(delegate(string directory)
            {
                string payload = Event("accepted-remote-not-local", "MNQ 06-27");
                using (var spool = NewSpool(directory)) spool.Enqueue(payload);
                // Model a server commit whose response or local durable ack was lost.
                using (var recovered = NewSpool(directory))
                {
                    Equal(payload, recovered.Peek().Json, "retry must preserve exact body and event ID");
                    recovered.Acknowledge("accepted-remote-not-local", Ack("accepted-remote-not-local", false, true));
                    Equal(0, recovered.PendingCount, "matching server duplicate acknowledgment should drain the head");
                }
            });
        }

        private static void AcknowledgmentRequiresExactId()
        {
            Equal("real-id", MffuLifecycleSpool.ExtractEventId("{\"event_id\":\"real-id\",\"message\":\"\\\"event_id\\\":\\\"decoy\\\"\"}"), "event ID extraction must use the unique top-level field");
            Throws<InvalidDataException>(delegate { MffuLifecycleSpool.ExtractEventId("{\"nested\":{\"event_id\":\"nested-only\"}}"); }, "nested-only event ID must fail closed");
            Throws<InvalidDataException>(delegate { MffuLifecycleSpool.ExtractEventId("{\"event_id\":\"first\",\"event_id\":\"second\"}"); }, "duplicate top-level event IDs must fail closed");
            True(MffuLifecycleSpool.AcknowledgementMatches(Ack("right-id", true, false), "right-id"), "accepted exact ID must acknowledge");
            True(MffuLifecycleSpool.AcknowledgementMatches(Ack("right-id", false, true), "right-id"), "duplicate exact ID must acknowledge");
            False(MffuLifecycleSpool.AcknowledgementMatches(Ack("wrong-id", true, false), "right-id"), "mismatched ID must not acknowledge");
            False(MffuLifecycleSpool.AcknowledgementMatches(ProfileBindingRejection("right-id"), "right-id"), "profile binding refusal must not count as a replay-safe duplicate");
            False(MffuLifecycleSpool.AcknowledgementMatches(ProfileBindingUnavailable("right-id"), "right-id"), "missing profile binding must not count as a replay-safe duplicate");
            False(MffuLifecycleSpool.AcknowledgementMatches("{\"accepted\":true,\"duplicate\":false,\"execution_authorized\":false,\"event_id\":\"right-id\",\"reason\":\"READBACK_PROFILE_BINDING_MISMATCH\"}", "right-id"), "profile binding refusal reason must never acknowledge");
            False(MffuLifecycleSpool.AcknowledgementMatches("{\"accepted\":true,\"duplicate\":false,\"execution_authorized\":false,\"event_id\":\"right-id\",\"event_id\":\"wrong-id\"}", "right-id"), "duplicate event-id properties must not acknowledge");
            False(MffuLifecycleSpool.AcknowledgementMatches("{\"accepted\":true,\"event_id\":\"right-id\"}", "right-id"), "missing authority field must not acknowledge");
            False(MffuLifecycleSpool.AcknowledgementMatches("{\"accepted\":true,\"duplicate\":false,\"execution_authorized\":true,\"event_id\":\"right-id\"}", "right-id"), "authorized response must not acknowledge readback");
            False(MffuLifecycleSpool.AcknowledgementMatches("{\"message\":\"\\\"event_id\\\":\\\"right-id\\\",\\\"accepted\\\":true,\\\"duplicate\\\":false,\\\"execution_authorized\\\":false\"}", "right-id"), "string decoys must not acknowledge readback");
            True(MffuLifecycleSpool.AcknowledgementMatches("{\"accepted\":true,\"duplicate\":false,\"execution_authorized\":false,\"event_id\":\"right-id\",\"nested\":{\"accepted\":false}}", "right-id"), "nested decoys must not change valid top-level fields");
            False(MffuLifecycleSpool.AcknowledgementMatches("{\"nested\":{\"accepted\":true,\"duplicate\":false,\"execution_authorized\":false,\"event_id\":\"right-id\"}}", "right-id"), "nested-only acknowledgment fields must not count");
            False(MffuLifecycleSpool.AcknowledgementMatches("{\"accepted\":true,\"accepted\":false,\"duplicate\":false,\"execution_authorized\":false,\"event_id\":\"right-id\"}", "right-id"), "duplicate accepted property must not acknowledge");
            False(MffuLifecycleSpool.AcknowledgementMatches("{\"accepted\":true,\"duplicate\":false,\"execution_authorized\":false,\"event_id\":\"right-id\",\"note\":1,\"note\":2}", "right-id"), "duplicate extra top-level property must not acknowledge");
            False(MffuLifecycleSpool.AcknowledgementMatches("{\"accepted\":true,\"duplicate\":true,\"execution_authorized\":false,\"event_id\":\"right-id\"}", "right-id"), "accepted and duplicate may not both be true");
            False(MffuLifecycleSpool.AcknowledgementMatches("{\"accepted\":false,\"duplicate\":false,\"execution_authorized\":false,\"event_id\":\"right-id\"}", "right-id"), "accepted and duplicate may not both be false");
            False(MffuLifecycleSpool.AcknowledgementMatches("{\"accepted\":true,\"duplicate\":false,\"execution_authorized\":false,\"event_id\":\"right-id\"", "right-id"), "malformed JSON must not acknowledge");
            False(MffuLifecycleSpool.AcknowledgementMatches("{\"accepted\":true,\"duplicate\":false,\"execution_authorized\":false,\"event_id\":\"right-id\"} trailing", "right-id"), "trailing junk must not acknowledge");
            False(MffuLifecycleSpool.AcknowledgementMatches("{\"accepted\":true,\"duplicate\":false,\"execution_authorized\":false,\"event_id\":\"right-id\\q\"}", "right-id"), "invalid string escape must not acknowledge");
            False(MffuLifecycleSpool.AcknowledgementMatches("[\"event_id\",\"right-id\"]", "right-id"), "non-object JSON must not acknowledge");
        }

        private static void MismatchedAckFaultsWithoutDrop()
        {
            WithDirectory(delegate(string directory)
            {
                using (var spool = NewSpool(directory))
                {
                    spool.Enqueue(Event("pending-after-mismatch", "MNQ 06-27"));
                    Throws<InvalidDataException>(delegate { spool.Acknowledge("pending-after-mismatch", Ack("other-event", true, false)); }, "wrong response ID must fault the spool");
                    Throws<IOException>(delegate { spool.Peek(); }, "mismatched response must stop further sends");
                }
                using (var recovered = NewSpool(directory)) Equal("pending-after-mismatch", recovered.Peek().EventId, "mismatched response must leave persisted event pending");
            });
        }

        private static void ProfileBindingRejectionDoesNotAcknowledge()
        {
            WithDirectory(delegate(string directory)
            {
                string path = Path.Combine(directory, "lifecycle-outbox.log");
                string payload = Event("profile-rejected-event", "MNQ 06-27");
                byte[] before;
                using (var spool = NewSpool(directory)) spool.Enqueue(payload);
                before = File.ReadAllBytes(path);
                using (var spool = NewSpool(directory))
                    Throws<InvalidDataException>(delegate
                    {
                        spool.Acknowledge("profile-rejected-event", ProfileBindingRejection("profile-rejected-event"));
                    }, "profile binding refusal must stop the spool without acknowledging");
                BytesEqual(before, File.ReadAllBytes(path), "profile binding refusal must preserve pending spool bytes");
                using (var recovered = NewSpool(directory))
                {
                    Equal(1, recovered.PendingCount, "profile binding refusal must preserve pending FIFO count");
                    Equal("profile-rejected-event", recovered.Peek().EventId, "profile binding refusal must preserve FIFO head");
                }
            });
        }

        private static void CrashBeforeReplaceKeepsUnackedSuffix()
        {
            WithDirectory(delegate(string directory)
            {
                string first = Event("ack-committed-before-replace", "MNQ 06-27");
                string second = Event("pending-suffix", "MES 06-27");
                using (var spool = NewSpool(directory)) { spool.Enqueue(first); spool.Enqueue(second); }
                string path = Path.Combine(directory, "lifecycle-outbox.log");
                // Model process death after the durable ACK append but before staged replace.
                string ackPrefix = "A|1|" + Convert.ToBase64String(Encoding.UTF8.GetBytes("ack-committed-before-replace"));
                string ackLine = ackPrefix + "|" + Hash(ackPrefix) + "\n";
                using (var stream = new FileStream(path, FileMode.Append, FileAccess.Write, FileShare.None))
                {
                    byte[] bytes = Encoding.ASCII.GetBytes(ackLine); stream.Write(bytes, 0, bytes.Length); stream.Flush(true);
                }
                File.WriteAllText(path + ".compact-crash.tmp", "partial-stage");
                using (var recovered = NewSpool(directory))
                {
                    Equal(second, recovered.Peek().Json, "restart before replace must retain the unacknowledged suffix");
                    True(!File.Exists(path + ".compact-crash.tmp"), "validated recovery should clean its incomplete orphan staging file");
                    recovered.Acknowledge("pending-suffix", Ack("pending-suffix", true, false));
                }
                // Successful File.Replace path is reopened by the normal FIFO test; verify the compact result here too.
                using (var replaced = NewSpool(directory)) Equal(0, replaced.PendingCount, "restart after atomic replace must preserve the committed ACK");
            });
        }

        private static void TornTailRecovery()
        {
            WithDirectory(delegate(string directory)
            {
                using (var spool = NewSpool(directory)) spool.Enqueue(Event("preserved", "MNQ 06-27"));
                string path = Path.Combine(directory, "lifecycle-outbox.log");
                byte[] completePrefix = File.ReadAllBytes(path);
                using (var stream = new FileStream(path, FileMode.Append, FileAccess.Write, FileShare.None))
                {
                    byte[] torn = Encoding.ASCII.GetBytes("E|999|partial");
                    stream.Write(torn, 0, torn.Length); stream.Flush(true);
                }
                using (var recovered = NewSpool(directory)) Equal("preserved", recovered.Peek().EventId, "valid pending event survives torn tail repair");
                True(File.ReadAllText(path).EndsWith("\n", StringComparison.Ordinal), "torn final append should be truncated to a complete record boundary");
                BytesEqual(completePrefix, File.ReadAllBytes(path), "valid torn-tail recovery must preserve exactly the complete-prefix bytes");
            });
        }

        private static void InteriorCorruptionFailsClosed()
        {
            WithDirectory(delegate(string directory)
            {
                using (var spool = NewSpool(directory))
                { spool.Enqueue(Event("corrupt-one", "MNQ 06-27")); spool.Enqueue(Event("corrupt-two", "MES 06-27")); }
                string path = Path.Combine(directory, "lifecycle-outbox.log");
                string text = File.ReadAllText(path, Encoding.ASCII);
                string[] lines = text.Split('\n');
                int hashOffset = lines[1].LastIndexOf('|');
                if (hashOffset < 0) throw new Exception("expected checksummed event record not found");
                char changed = lines[1][lines[1].Length - 1] == '0' ? '1' : '0';
                lines[1] = lines[1].Substring(0, lines[1].Length - 1) + changed;
                File.WriteAllText(path, String.Join("\n", lines), Encoding.ASCII);
                byte[] corrupt = File.ReadAllBytes(path);
                Throws<InvalidDataException>(delegate { NewSpool(directory); }, "complete interior checksum failure must block recovery");
                BytesEqual(corrupt, File.ReadAllBytes(path), "corrupt source must remain available for diagnosis");
            });
        }

        private static void BindingMismatchFailsClosed()
        {
            WithDirectory(delegate(string directory)
            {
                using (var spool = NewSpool(directory)) spool.Enqueue(Event("bound-event", "MNQ 06-27"));
                string path = Path.Combine(directory, "lifecycle-outbox.log");
                byte[] before = File.ReadAllBytes(path);
                Throws<InvalidDataException>(delegate { new MffuLifecycleSpool(directory, "http://127.0.0.1:8792", Binding); }, "different endpoint must block old spool");
                Throws<InvalidDataException>(delegate { new MffuLifecycleSpool(directory, Endpoint, "mffu-readback-v2:ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"); }, "different profile/account binding must block old spool");
                BytesEqual(before, File.ReadAllBytes(path), "mismatched binding must preserve old spool");
            });
            WithDirectory(delegate(string directory)
            {
                string path = Path.Combine(directory, "lifecycle-outbox.log");
                Directory.CreateDirectory(directory);
                string legacyBinding = Endpoint + "\n" + Binding.Replace("mffu-readback-v2:", "mffu-readback-v1:");
                string headerPrefix = "H|0|" + Convert.ToBase64String(Encoding.UTF8.GetBytes(legacyBinding));
                string payload = "{\"event_id\":\"bound-torn-event\",\"schema_version\":\"icarus.mffu-lifecycle-event/1\"}";
                string eventPrefix = "E|1|" + Convert.ToBase64String(Encoding.UTF8.GetBytes(payload));
                string legacy = headerPrefix + "|" + Hash(headerPrefix) + "\n" +
                    eventPrefix + "|" + Hash(eventPrefix) + "\nE|999|incomplete-profile-tail";
                File.WriteAllBytes(path, Encoding.ASCII.GetBytes(legacy));
                byte[] before = File.ReadAllBytes(path);
                Throws<InvalidDataException>(delegate
                {
                    NewSpool(directory);
                }, "profile mismatch must reject before repairing a torn tail");
                BytesEqual(before, File.ReadAllBytes(path), "legacy profile and torn tail must preserve every spool byte");
            });
            WithDirectory(delegate(string directory)
            {
                using (var spool = NewSpool(directory)) spool.Enqueue(Event("endpoint-torn-event", "MNQ 06-27"));
                string path = Path.Combine(directory, "lifecycle-outbox.log");
                using (var stream = new FileStream(path, FileMode.Append, FileAccess.Write, FileShare.None))
                {
                    byte[] torn = Encoding.ASCII.GetBytes("E|999|incomplete-endpoint-tail");
                    stream.Write(torn, 0, torn.Length); stream.Flush(true);
                }
                byte[] before = File.ReadAllBytes(path);
                Throws<InvalidDataException>(delegate
                {
                    new MffuLifecycleSpool(directory, "http://127.0.0.1:8792", Binding);
                }, "endpoint mismatch must reject before repairing a torn tail");
                BytesEqual(before, File.ReadAllBytes(path), "endpoint mismatch and torn tail must preserve every spool byte");
            });
            WithDirectory(delegate(string directory)
            {
                using (var spool = NewSpool(directory)) spool.Enqueue(Event("profile-torn-event", "MNQ 06-27"));
                string path = Path.Combine(directory, "lifecycle-outbox.log");
                using (var stream = new FileStream(path, FileMode.Append, FileAccess.Write, FileShare.None))
                {
                    byte[] torn = Encoding.ASCII.GetBytes("E|999|incomplete-profile-tail");
                    stream.Write(torn, 0, torn.Length); stream.Flush(true);
                }
                byte[] before = File.ReadAllBytes(path);
                Throws<InvalidDataException>(delegate
                {
                    new MffuLifecycleSpool(directory, Endpoint,
                        "mffu-readback-v2:ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff");
                }, "profile mismatch must reject before repairing a torn tail");
                BytesEqual(before, File.ReadAllBytes(path), "profile mismatch and torn tail must preserve every spool byte");
            });
            WithDirectory(delegate(string directory)
            {
                Throws<InvalidDataException>(delegate { new MffuLifecycleSpool(directory, "http://example.com:8791", Binding); }, "non-loopback endpoint must be refused");
            });
        }

        private static void CapacityAndWriteFailure()
        {
            WithDirectory(delegate(string directory)
            {
                using (var spool = new MffuLifecycleSpool(directory, Endpoint, Binding, 1, 8192))
                {
                    spool.Enqueue(Event("capacity-first", "MNQ 06-27"));
                    Throws<IOException>(delegate { spool.Enqueue(Event("capacity-second", "MES 06-27")); }, "capacity must fault without eviction");
                }
            });
            WithDirectory(delegate(string directory)
            {
                const string id = "near-limit-event";
                string payload = "{\"event_id\":\"" + id + "\",\"padding\":\"" + new string('x', 350) + "\"}";
                using (var spool = new MffuLifecycleSpool(directory, Endpoint, Binding, 1, 1024))
                {
                    spool.Enqueue(payload);
                    Equal(payload, spool.Peek().Json, "near-limit event should be accepted with its ACK space reserved");
                    spool.Acknowledge(id, Ack(id, true, false));
                }
                using (var recovered = new MffuLifecycleSpool(directory, Endpoint, Binding, 1, 1024))
                    Equal(0, recovered.PendingCount, "near-limit accepted event and its durable ACK should drain across restart");
            });
            WithDirectory(delegate(string directory)
            {
                var spool = NewSpool(directory);
                string path = Path.Combine(directory, "lifecycle-outbox.log");
                using (var lockFile = new FileStream(path, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
                    Throws<IOException>(delegate { spool.Enqueue(Event("write-failure", "MNQ 06-27")); }, "unavailable durable append must fail closed");
                Throws<IOException>(delegate { spool.Enqueue(Event("after-fault", "MES 06-27")); }, "failed spool must stay faulted");
                spool.Dispose();
                using (var recovered = NewSpool(directory)) Equal(0, recovered.PendingCount, "failed append must not fabricate an event");
            });
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true, ExactSpelling = true)]
        [return: MarshalAs(UnmanagedType.U1)]
        private static extern bool CreateSymbolicLinkW(string link, string target, uint flags);

        private static void PrivateSpoolPaths()
        {
            WithDirectory(delegate(string directory)
            {
                using (var spool = NewSpool(directory)) spool.Enqueue(Event("acl-event", "MNQ 06-27"));
                string path = Path.Combine(directory, "lifecycle-outbox.log");
                byte[] before = File.ReadAllBytes(path);
                FileSecurity security = new FileInfo(path).GetAccessControl();
                security.AddAccessRule(new FileSystemAccessRule(
                    new SecurityIdentifier(WellKnownSidType.WorldSid, null), FileSystemRights.Read,
                    AccessControlType.Allow));
                new FileInfo(path).SetAccessControl(security);
                Throws<IOException>(delegate { NewSpool(directory); }, "broader existing spool file ACL must fail closed");
                BytesEqual(before, File.ReadAllBytes(path), "ACL failure must preserve existing spool bytes");
            });
            WithDirectory(JunctionAncestorFailsBeforeCreation);
            WithDirectory(FileLinksFailBeforeMutation);
        }

        private static void JunctionAncestorFailsBeforeCreation(string root)
        {
            string outside = Directory.CreateDirectory(Path.Combine(root, "outside")).FullName;
            string junction = Path.Combine(root, "redirected");
            string sentinel = Path.Combine(outside, "sentinel");
            byte[] before = Encoding.ASCII.GetBytes("must not change");
            File.WriteAllBytes(sentinel, before);
            var start = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "cmd.exe"),
                "/d /c mklink /J redirected outside")
            { WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true };
            using (Process process = Process.Start(start))
            {
                process.WaitForExit();
                Equal(0, process.ExitCode, "create test junction");
            }
            try
            {
                string missing = Path.Combine(junction, "missing", "spool");
                Throws<IOException>(delegate { using (MffuLifecycleSpool.AcquireOwnerLease(missing)) { } },
                    "junction ancestor must fail before lease acquisition");
                False(Directory.Exists(Path.Combine(outside, "missing")), "junction target must receive no directories");
                Equal(1, Directory.GetFileSystemEntries(outside).Length, "junction target must receive no spool files");
                BytesEqual(before, File.ReadAllBytes(sentinel), "junction sentinel changed");
            }
            finally { Directory.Delete(junction); }
        }

        private static void FileLinksFailBeforeMutation(string root)
        {
            string directory = Directory.CreateDirectory(Path.Combine(root, "spool")).FullName;
            foreach (string name in new[] { "lifecycle-outbox.log", "lifecycle-outbox.log.owner.lock" })
            {
                string link = Path.Combine(directory, name);
                string target = Path.Combine(root, "outside-" + name);
                // Flag 2 allows link creation in Windows developer mode. Older hosts require privilege.
                if (!CreateSymbolicLinkW(link, target, 2) && !CreateSymbolicLinkW(link, target, 0))
                {
                    int error = Marshal.GetLastWin32Error();
                    if (error != 1314) throw new IOException("Cannot create test file link (Windows error " + error + ").");
                    Console.WriteLine("SKIP spool file symlinks: Windows link privilege unavailable (1314).");
                    return;
                }
                try
                {
                    Throws<IOException>(delegate { using (NewSpool(directory)) { } }, "dangling spool link must fail");
                    False(File.Exists(target), "dangling link target must stay absent");
                    byte[] before = Encoding.ASCII.GetBytes("must not change");
                    File.WriteAllBytes(target, before);
                    Throws<IOException>(delegate { using (NewSpool(directory)) { } }, "live spool link must fail");
                    BytesEqual(before, File.ReadAllBytes(target), "file link sentinel changed");
                    True((File.GetAttributes(link) & FileAttributes.ReparsePoint) != 0, "spool link must remain intact");
                    Equal(1, Directory.GetFileSystemEntries(directory).Length, "no sibling spool files may be created");
                }
                finally { File.Delete(link); }
            }
        }

        private static void LegacyPendingSpoolWithoutAckReserve()
        {
            WithDirectory(delegate(string directory)
            {
                Directory.CreateDirectory(directory);
                string binding = Endpoint + "\n" + Binding;
                string headerPrefix = "H|0|" + Convert.ToBase64String(Encoding.UTF8.GetBytes(binding));
                string payload = "{\"event_id\":\"legacy-near-limit\",\"padding\":\"" + new string('x', 850) + "\"}";
                string eventPrefix = "E|1|" + Convert.ToBase64String(Encoding.UTF8.GetBytes(payload));
                string legacy = headerPrefix + "|" + Hash(headerPrefix) + "\n" + eventPrefix + "|" + Hash(eventPrefix) + "\n";
                byte[] legacyBytes = Encoding.ASCII.GetBytes(legacy);
                True(legacyBytes.Length >= 1024, "legacy fixture must occupy the minimum spool capacity");
                string path = Path.Combine(directory, "lifecycle-outbox.log");
                File.WriteAllBytes(path, legacyBytes);
                byte[] before = File.ReadAllBytes(path);
                Throws<InvalidDataException>(delegate
                { new MffuLifecycleSpool(directory, Endpoint, Binding, 512, legacyBytes.Length); },
                    "pre-reservation near-limit spool must fail closed before replay when its ACK cannot fit");
                BytesEqual(before, File.ReadAllBytes(path), "blocked legacy spool must preserve all unacknowledged bytes");
            });
        }

        private static void OnlyOneSpoolOwnerPerDirectory()
        {
            WithDirectory(delegate(string directory)
            {
                var lease = MffuLifecycleSpool.AcquireOwnerLease(directory);
                using (var first = new MffuLifecycleSpool(directory, Endpoint, Binding, preacquiredLease: lease))
                {
                    first.Enqueue(Event("single-owner-event", "MNQ 06-27"));
                    Throws<IOException>(delegate { MffuLifecycleSpool.AcquireOwnerLease(directory); }, "second owner must fail before it can pair");
                    Equal("single-owner-event", first.Peek().EventId, "second owner failure must not affect first owner state");
                }
                using (var afterRelease = NewSpool(directory))
                    Equal("single-owner-event", afterRelease.Peek().EventId, "a new owner may recover after prior owner disposes");
            });
        }

        private static void PreacquiredLeaseReleasedOnEarlyValidationFailure()
        {
            WithDirectory(delegate(string directory)
            {
                MffuLifecycleSpool.OwnerLease lease = MffuLifecycleSpool.AcquireOwnerLease(directory);
                Throws<InvalidDataException>(delegate
                {
                    new MffuLifecycleSpool(directory, Endpoint, "malformed-binding", preacquiredLease: lease);
                }, "malformed binding must reject construction");
                using (MffuLifecycleSpool.OwnerLease recovered = MffuLifecycleSpool.AcquireOwnerLease(directory))
                    True(recovered != null, "constructor failure must immediately release pre-acquired owner lease");
            });
        }

        private static void PairCodePersistenceFailureDisposesReadySpool()
        {
            WithDirectory(delegate(string directory)
            {
                MffuLifecycleSpool.OwnerLease lease = MffuLifecycleSpool.AcquireOwnerLease(directory);
                Throws<IOException>(delegate
                {
                    MffuLifecycleSpool.CreateAfterPairing(directory, Endpoint, Binding, lease,
                        delegate { throw new IOException("injected pairing-code persistence failure"); });
                }, "pair-code persistence failure must abort AddOn setup");
                using (MffuLifecycleSpool.OwnerLease recovered = MffuLifecycleSpool.AcquireOwnerLease(directory))
                { True(recovered != null, "pair-code persistence failure must dispose spool and release owner lease"); }
                using (MffuLifecycleSpool recoveredSpool = NewSpool(directory))
                    Equal(0, recoveredSpool.PendingCount, "failed pairing setup must not leave a live spool owner");
            });
        }

        private static MffuLifecycleSpool NewSpool(string directory)
        { return new MffuLifecycleSpool(directory, Endpoint, Binding); }

        private static string Event(string id, string instrument)
        {
            return "{\"schema_version\":\"icarus.mffu-ninjatrader-event/2\",\"event_id\":\"" + id +
                "\",\"kind\":\"ORDER_UPDATE\",\"account_name\":\"Sim101\",\"instrument\":\"" + instrument + "\"}";
        }

        private static string Ack(string id, bool accepted, bool duplicate)
        {
            return "{\"accepted\":" + (accepted ? "true" : "false") + ",\"duplicate\":" +
                (duplicate ? "true" : "false") + ",\"execution_authorized\":false,\"event_id\":\"" + id + "\"" +
                (duplicate ? ",\"reason\":\"DUPLICATE_ACCOUNT_EVENT\"}" : "}");
        }

        private static string ProfileBindingRejection(string id)
        {
            return "{\"accepted\":false,\"duplicate\":true,\"execution_authorized\":false,\"event_id\":\"" +
                id + "\",\"reason\":\"READBACK_PROFILE_BINDING_MISMATCH\"}";
        }

        private static string ProfileBindingUnavailable(string id)
        {
            return "{\"accepted\":false,\"duplicate\":true,\"execution_authorized\":false,\"event_id\":\"" +
                id + "\",\"reason\":\"READBACK_PROFILE_BINDING_UNAVAILABLE\"}";
        }

        private static string Hash(string value)
        {
            using (var sha = System.Security.Cryptography.SHA256.Create())
            {
                byte[] digest = sha.ComputeHash(Encoding.ASCII.GetBytes(value));
                var builder = new StringBuilder();
                foreach (byte item in digest) builder.Append(item.ToString("x2", System.Globalization.CultureInfo.InvariantCulture));
                return builder.ToString();
            }
        }

        private static void WithDirectory(Action<string> action)
        {
            string directory = Path.Combine(Path.GetTempPath(), "icarus-mffu-spool-test-" + Guid.NewGuid().ToString("N"));
            try { action(directory); }
            finally { if (Directory.Exists(directory)) Directory.Delete(directory, true); }
        }

        private static void Run(string name, Action action, ref int passed)
        { action(); passed++; }

        private static void True(bool value, string message) { if (!value) throw new Exception(message); }
        private static void False(bool value, string message) { True(!value, message); }
        private static void Equal<T>(T expected, T actual, string message)
        { if (!Object.Equals(expected, actual)) throw new Exception(message + "; expected=" + expected + ", actual=" + actual); }
        private static void BytesEqual(byte[] expected, byte[] actual, string message)
        {
            if (expected.Length != actual.Length) throw new Exception(message);
            for (int i = 0; i < expected.Length; i++) if (expected[i] != actual[i]) throw new Exception(message);
        }
        private static void Throws<T>(Action action, string message) where T : Exception
        {
            try { action(); }
            catch (T) { return; }
            throw new Exception(message);
        }
    }
}
