export function receptiveFieldRows(kernel: number, stride: number, layers: number) {
  let field = 1;
  let jump = 1;
  return Array.from({ length: layers }, (_, i) => {
    field += (kernel - 1) * jump;
    jump *= stride;
    return { layer: i + 1, field, jump };
  });
}

const escapeHtml = (text: string) => text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");

export function receptiveFieldHtml(title: string, initial: { kernel: number; stride: number; layers: number }) {
  const kernels = [3, 5];
  const strides = [1, 2];
  const layers = [1, 2, 3, 4, 5, 6];
  function controls(name: string, values: number[], selected: number) {
    return `<fieldset><legend>${name}</legend>${values.map((value) =>
      `<label><input type="radio" name="${name}" id="${name}${value}" ${value === selected ? "checked" : ""}>${value}</label>`).join("")}</fieldset>`;
  }
  const rules: string[] = [];
  const views: string[] = [];
  for (const kernel of kernels) for (const stride of strides) for (const count of layers) {
    const key = `k${kernel}s${stride}l${count}`;
    rules.push(`main:has(#Kernel${kernel}:checked):has(#Stride${stride}:checked):has(#Layers${count}:checked) #${key}{display:grid}`);
    const rows = receptiveFieldRows(kernel, stride, count);
    const { field } = rows[count - 1];
    const side = Math.min(field, 29);
    const inset = (29 - side) / 2;
    views.push(`<section id="${key}"><svg viewBox="0 0 29 29" role="img" aria-label="Centered receptive field ${field} by ${field}">
      <defs><pattern id="grid-${key}" width="1" height="1" patternUnits="userSpaceOnUse"><path d="M 1 0 H 0 V 1"
      fill="none" stroke="#b7c5c4" stroke-width=".045"/></pattern></defs>
      <rect width="29" height="29" fill="url(#grid-${key})"/>
      <rect x="${inset}" y="${inset}" width="${side}" height="${side}" fill="#bce5dc" fill-opacity=".66" stroke="#087d71" stroke-width=".13"/>
      <rect x="14" y="14" width="1" height="1" fill="#526db1"/></svg>
      <div><h2>${field} × ${field}</h2><p>Theoretical receptive field of the center unit</p>
      <table><thead><tr><th>Layer</th><th>Jump</th><th>Field</th></tr></thead><tbody>${rows.map((row) =>
        `<tr><th scope="row">${row.layer}</th><td>${row.jump}</td><td>${row.field} × ${row.field}</td></tr>`).join("")}
      </tbody></table></div></section>`);
  }
  const caption = escapeHtml(title);
  return `<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>${caption}</title>
<style>
body{font:16px system-ui;margin:0;background:#f5f8f7;color:#173231} main{max-width:850px;margin:auto;padding:24px}
fieldset{display:inline-flex;gap:12px;border:1px solid #c4d5d4;border-radius:8px;margin:0 8px 12px 0}
label{display:inline-flex;align-items:center;gap:4px} input{accent-color:#087d71}
section{display:none;grid-template-columns:1fr 1fr;gap:24px;padding:16px;background:white;border-radius:12px}
svg{width:100%;border:1px solid #c4d5d4} table{width:100%;border-collapse:collapse;text-align:left}
td,th{padding:8px;border-bottom:1px solid #d6e1e0} @media(max-width:540px){section{grid-template-columns:1fr}}
${rules.join("\n")}
</style><main><h1>${caption}</h1>${controls("Kernel", kernels, initial.kernel)}
${controls("Stride", strides, initial.stride)}${controls("Layers", layers, initial.layers)}
${views.join("\n")}<p>Each layer adds (kernel − 1) × the previous jump. Stride multiplies the jump.</p></main></html>`;
}
