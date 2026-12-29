import { cx } from "../../../lib/connectionsCopy";
import { getConnectorToolDetail } from "../../../lib/rest";
import { useFetchOnActive } from "../../../lib/useFetchOnActive";
import { FetchRetry } from "../FetchRetry";

function record(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

function inputType(field: unknown, depth = 0): string {
  if (!record(field) || depth > 8) return "";
  if (typeof field.type === "string") return field.type;
  if (Array.isArray(field.type)) return field.type.filter((t) => typeof t === "string").join(" | ");
  const alternatives = field.anyOf ?? field.oneOf;
  return Array.isArray(alternatives) ? alternatives.map((item) => inputType(item, depth + 1)).filter(Boolean).join(" | ") : "";
}

function Inputs({ schema }: { schema: Record<string, unknown> }) {
  const properties = record(schema.properties) ? Object.entries(schema.properties) : [];
  const required = new Set(Array.isArray(schema.required) ? schema.required : []);
  if (!properties.length) return <span className="text-[var(--muted)]">{cx("noInputs")}</span>;
  return (
    <ul className="max-h-64 space-y-2 overflow-y-auto pr-2">
      {properties.map(([name, field]) => (
        <li key={name} className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
          <code className="rounded-md bg-[var(--bg)] px-1.5">{name}</code>
          <i>{inputType(field)}</i>
          <span>{cx(required.has(name) ? "inputRequired" : "inputOptional")}</span>
          {record(field) && typeof field.description === "string" && <span>{field.description}</span>}
          {record(field) && Object.hasOwn(field, "default") && (
            <span>{cx("default")} <code>{JSON.stringify(field.default)}</code></span>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Mount only for an open tool. Provider text and JSON are untrusted. */
export function ToolInputs({ server, name }: { server: string; name: string }) {
  const { data, status, retry } = useFetchOnActive(true, () => getConnectorToolDetail(server, name), null);
  if (!data) return <FetchRetry status={status} onRetry={retry} />;
  const schema = data.input_schema;
  return (
    <div className="space-y-4 pb-3 text-sm [overflow-wrap:anywhere]">
      {data.description && <p className="whitespace-pre-wrap leading-relaxed">{data.description}</p>}
      <dl className="grid grid-cols-1 gap-x-4 gap-y-2 text-[var(--muted)] @md:grid-cols-[28%_minmax(0,1fr)] @md:gap-y-4">
        <dt>{cx("toolName")}</dt>
        <dd className="font-mono text-[var(--fg)]">{data.name}</dd>
        <dt>{cx("inputs")}</dt>
        <dd>{schema ? <Inputs schema={schema} /> : cx("noSchema")}</dd>
        {schema && (
          <>
            <dt>{cx("schema")}</dt>
            <dd>
              <details className="text-[var(--fg)]">
                <summary className="w-fit cursor-pointer underline underline-offset-4">{cx("rawSchema")}</summary>
                <pre className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-[var(--bg)] p-3 text-xs">{JSON.stringify(schema, null, 2)}</pre>
              </details>
            </dd>
          </>
        )}
      </dl>
    </div>
  );
}
