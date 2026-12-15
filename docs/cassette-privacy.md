# Cassette privacy and sharing

Recordings contain raw prompts, model responses, tool arguments/results, final
outputs, errors, and metadata. They may contain secrets, private documents, or
personal information. Local recording does not grant permission to publish data.
There is no automatic redaction guarantee.

1. Prefer synthetic inputs and test-only accounts before recording.
2. Keep `.agentrewind/` ignored. New cassette files use owner-only access on POSIX. Windows relies on folder permissions and
   existing files and backups retain their prior permissions until rewritten.
3. Inspect every field, including nested responses, errors and stream chunks.
4. For public regression fixtures, re-record an entirely synthetic workflow and
   replay it successfully. Review generated test source and its imported entrypoint.
5. Copy only the reviewed fixture into an explicit test-fixture directory and set
   the store home accordingly. Never force-add your entire local store.

Editing recorded requests or results may invalidate fingerprints or change what a
regression test establishes. Schema 1 must be re-recorded, not relabeled as schema 2.
If a secret was published, remove access and rotate it; deleting the current file
does not remove copies from history, forks, caches, or backups.

The viewer displays raw data. Run it only on localhost in a trusted user session.
