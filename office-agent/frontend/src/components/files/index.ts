// What other parts of the app use from the files feature: import it from here, not from
// the feature's files, so the files can move and change behind this list.

export { FilesPanel } from "./FilesPanel";
export { FileIcon, FileSheetIcon } from "./fileIcons";
// A loader, not the component, so pdf.js stays out of the bundle until a Word file is shown.
export const loadWordPreview = () => import("./WordPreview");
