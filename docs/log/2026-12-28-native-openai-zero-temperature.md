# Native OpenAI fixed-zero temperature (Bug 406 follow-up)

The maintainer's native OpenAI real-key retest of main `e6a699f8` showed that
automatic review still returned HTTP 400 on GPT-6.2 Sol and that several other
recent GPT models reject a fixed zero temperature. #2067 handled GPT-6 Luna
only. The workflow draft and revision calls use the same fixed-zero option.

## Shipped

- Record verified fixed-zero support in the existing native-model catalog
  overrides, along with the maintainer's source and check date. An unknown
  capability preserves the previous request; the prior Luna alias behavior
  remains intact. The [official Sol model page](https://developers.openai.com/api/docs/models/gpt-5.6-sol)
  identifies `gpt-5.6` as a Sol alias. Its separate catalog row follows the maintainer's observed
  Sol capability; the alias itself has not been tested live.
- The native OpenAI adapter omits only the fixed zero on models verified not to
  support it. It does not change routing, explicit compatible gateway
  formats, request effort, automatic review decisions or fallback behavior.
- Test the real SDK over a synthetic HTTP transport through automatic review
  and workflow draft/revision for every reported model, older controls,
  unrecognized models, gateways, the second-stage block and Responses tools.
  GPT-5.6 Sol's default SDK Responses route already omits zero; its explicit
  native Chat Completions path is included as a separate regression.

## Not verified

- Real model: the maintainer will repeat the native provider matrix with their
  own key. No paid call or external provider account was used by this change.
