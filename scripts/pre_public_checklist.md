# Before you make the GitHub repo public (for the team, no coding needed)

Do these in order. Do not switch the repo from Private to Public until every box is ticked.
If any step fails, stop and ask; do not "fix it later".

1. [ ] **Run the check.** Open Terminal in the project folder and run: `bash scripts/security_check.sh`
   The last line must say `SECURITY CHECK: PASS`. If it says FAIL, read the lines above it. Anything marked FAIL needs fixing first.
   - `pip-audit` FAIL means a library we use has a known security hole. Tell the builders; do not ignore it.
   - "found in <file>" in step 2 means a real key was saved in the project or its history. Go to step 5 now.
2. [ ] **Make sure your real keys are in `.env` first.** The check looks for the exact keys, so it needs the `.env` file on the machine where you run it. Without one it prints `FAIL: no .env on this machine, key-value check did not run`, which counts as a failure. Run it on every machine that ever held a key. (`--allow-no-env` exists only for fresh-clone tests; never use it for this checklist.)
3. [ ] **Look at the repo page on GitHub while it is still Private.** Click through the file list. You should see no `.env`, no PDF files, no folder called `data` or `third_party_local`. If you see one, stop.
4. [ ] **Check the demo video and screenshots frame by frame** (play at slow speed, or pause every few seconds). Look for: a `.env` file open in an editor, a terminal showing `env` or `printenv`, a provider website page showing an API key, a terminal history showing a key, an email with a key. If you spot one, re-record and treat that key as exposed (step 5). Have a second person watch it too.
5. [ ] **Rotate any key that was ever exposed.** "Exposed" means it was committed, pasted in chat or email, shown on video, or sat in a public place, even briefly. Make a new key at the provider (or ask the organisers to revoke and reissue theirs) and put the new one only in `.env`. Deleting the file or commit is NOT enough: the old key still works until it is revoked. Write one paragraph in the private notes saying what happened and when.
6. [ ] **If a key was committed:** after rotating, tell the builders. They will clean the history or create a fresh repo. Do not make the old repo public.
7. [ ] **Confirm the licence documents.** `THIRD_PARTY.md` exists and says the NBC PDF and CubiCasa5K are not included. Choosing the repo's own licence is your decision (ask a lawyer if you plan to commercialise).
8. [ ] **Turn on GitHub's protection** right after switching to Public: Settings, Code security, enable "Secret scanning" and "Push protection". Take a screenshot for the private notes.
9. [ ] **Fresh-machine test.** Clone the public (or still private) repo into a new folder with no `.env` and run the replay command from the README. It must work without any key.
10. [ ] **After judging (14 Dec):** if any key was shared with the organisers, ask them to revoke it.
