# Keep provider and connector settings in the active configuration (shipped)

Why: adding the first custom provider or connector from a folder without its own settings could create a partial project configuration. On restart it hid existing settings, including a disabled paid-search preference.

## Shipped
- The provider and connector routes use the same settings writer as the settings form. Existing project settings still take precedence; otherwise an existing app-data configuration stays active.

## Not verified
- Windows: native desktop startup and the operating-system credential store.
