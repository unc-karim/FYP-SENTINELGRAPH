# Hassan’s Friday update

- I fixed two places where the verifier could see a request but lacked proof of what happened. It can now trace a private-memory read to the exact version the agent received. For email, it checks the content SQLite actually stored for the recipient.
- I tried reading an older note after saving a newer version. Both verifiers saw the same checkpointed test run. The earlier verifier returned unknown. Mine traced the read back to the first write and placed the policy violation at action 2.
- I checked three internal emails. The full test message and a reminder containing only the registered phrase were both traced to action 4. Sending the same content to an approved recipient was verified safe.
- I replayed the reviewed archive and rebuilt Karim’s 11,700 forecasting rows. All 324 sessions passed replay. The feature rows and labels matched the previous export. Every unknown outcome kept blank forecast targets.
- On the original eight-session benchmark, checking the checkpoint once per batch took 0.81 seconds, down from 3.29 seconds when the same evidence was staged repeatedly. Both paths produced the same results.
- Our last live Qwen measurements are still the ones below. The new receipts worked on the local runtime with a scripted client. Their effect on Qwen needs a new lab capture.

![Before and after on the saved live cohort](saved-qwen-comparison.png)

[Technical report and case-by-case evidence](README.md) · [Runtime cost and regression results](PERFORMANCE.md)
