# Reply language after completion checks (Bug 407)

The maintainer reported final replies in a different language after the app's
completion checks. The checks add an English notice as the last model input,
while the user's words and any later steer are still in the conversation.

## Change
- Every plan, delivery, request and silent-reply completion notice now reminds
  the model to follow the latest explicit reply-language instruction, otherwise
  keep the language of the conversation. The check and file language do not
  decide the reply language.
- Both completion-check entry points use the same notice builder. The notices
  keep their hidden marker, existing checks, retry limit and model-call count.
  No system prompt, tool list, skill, locale detector or provider changed.

## Verification
- Scripted models recording the real graph's outgoing messages cover Chinese,
  Japanese, Korean, English and Spanish, a short ambiguous request with earlier
  context, an explicit language switch mid-turn, a turn-ending reaction and
  repeated silent replies. A synthetic DOCX with English content and a Chinese
  request is saved and reopened unchanged. The no-check control makes no extra
  model call.

## Not verified
- A live provider's actual language choice; the synthetic model does not prove
  that any provider will comply. Real-key acceptance is separate (#1992).
- Native Office receipt control hit the same permission error on the original
  and corrected source in the cloud. Full verification requires a normal
  locked environment and CI.
