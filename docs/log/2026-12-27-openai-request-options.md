# Native OpenAI tool calls and fixed-temperature requests (shipped)

The maintainer reported HTTP 400 errors for reasoning tool calls and automatic review.
The connection test could also pass when the configured effort would cause a request to fail.
See bugs 405 and 406 in #2065 and the provider checks in #1992.

## Shipped

- Native OpenAI GPT-5.5 and GPT-5.6 tool calls with reasoning effort use Responses.
  The SDK converts the tool schema and effort. Explicit gateway formats still take precedence.
- The provider form tests the tool round trip at the configured default effort. Doctor uses
  the same effort mapping for its single short request. Unknown capabilities get no effort field.
- The native GPT-6 Luna adapter omits a fixed zero temperature. Review, workflow drafting
  and revision retain their existing outcomes and use zero on models that accept it.

## Not verified

- The tests use the real SDK and synthetic HTTP responses. Live provider acceptance remains
  with the Coscribe project under #1992.
