import en from "../locales/en/toolTitles.json";
import zh from "../locales/zh-CN/toolTitles.json";
import { area } from "./i18n";
import { runsInBackground } from "./taskCard";
import { connectorOfTool, connectorToolLabel } from "./toolLabels";
import CURRENT_NAMES from "./toolTitles.gen.json";
import type { SummaryParts } from "./transcriptGrouping";

type Args = Record<string, unknown>;
export type Show = "picture" | "text" | "list";
type Phrase = keyof typeof en;
const phrase = area(en, zh);

/** What a tool's card says. `title` is a phrase of `locales/<language>/toolTitles.json`, and all a
 * row holds when NAMED_BY finds the right {name} for it; `name` is the argument to name instead, or
 * a function that finds it. `kind` stands in when a call names nothing ("Read a web page"). */
interface ToolTitle {
  title: Phrase;
  name?: string | ((args: Args) => string | undefined);
  kind?: Phrase;
  /** What the card holds when it is opened; without it, the title is the whole card. */
  show?: Show;
}

const NAMED_BY = ["path", "file_path", "paths", "query", "url", "description", "name"];
const FILE_ARGUMENTS = new Set(["path", "file_path", "paths", "source", "source_path", "image_path", "folder"]);
const NAMES_SHOWN = 3;

/** One row for every built-in tool: `toolCallTitles.test.ts` fails on a tool without one, so a
 * tool's own id can't reach a reader. */
const TITLES: Record<string, Phrase | ToolTitle | ((args: Args) => ToolTitle)> = {
  Read: { title: "read", show: "text" },
  Write: "wrote", Edit: "edited", MultiEdit: "edited",
  CopyFile: { title: "copied", name: "source" },
  MoveFile: { title: "moved", name: "source" },
  DeleteFile: "deleted", FileInfo: "checked", ConvertFile: "converted",
  Glob: ({ path, pattern }) =>
    pattern && pattern !== "*" ? { title: "foundFiles", name: "pattern", show: "list" }
      : { title: path && path !== "." ? "listed" : "listedFiles", show: "list" },
  Grep: { title: "searchedFiles", name: "query", show: "list" },
  RequestFolderAccess: { title: "askedForFolder", name: "folder" },
  ListArtifacts: { title: "listedArtifacts", show: "list" },

  WriteDocument: "wrote", InsertDocumentText: "addedTextTo", ReplaceDocumentText: "changedTextIn",
  DeleteDocumentText: "deletedTextFrom", EditDocumentStructure: "edited", AddDocumentChart: "addedChartTo",
  AddDocumentImage: "addedImageTo",
  EmbedDocumentFile: { title: "embedded", name: "file_path" },
  InsertWordDesign: "addedDesignTo",
  ReadDocumentReview: { title: "readReview", show: "list" },
  EditDocumentReview: "changedReview", AcceptTrackedChanges: "acceptedChanges",
  RejectTrackedChanges: "rejectedChanges",
  CheckDocument: { title: "checked", show: "list" },
  CompareDocuments: { title: "compared", name: comparedFiles, kind: "twoVersions", show: "list" },

  WriteCells: "wrote", EditSpreadsheet: "edited", RecalculateSpreadsheet: "recalculated",
  ShowSpreadsheetChart: "charted", WritePdf: "wrote", EditPdf: "edited",

  WritePresentation: "wrote", BuildPresentation: "builtDeck",
  PreviewSlides: { title: "previewed", show: "picture" },
  ReadPresentationDesign: "readDesign", ReadThemeColors: "readColors", EditThemeColors: "changedColors",
  ReadSlideXml: "readSlide", EditSlideXml: "editedSlide",
  ExtractTemplate: { title: "savedTemplate", name: "name" },
  FillTemplate: "madeFromTemplate", DuplicateSlide: "duplicatedSlide", MoveSlide: "movedSlide",
  DeleteSlide: "deletedSlide", SetSpeakerNotes: "wroteNotes", SetTransition: "setTransition",
  SetSlideBackground: "setBackground", ListShapes: "listedShapes", ListSlideOptions: "listedOptions",
  AddShape: "addedShape", EditShape: "editedShape", DeleteShape: "deletedShape",
  AddShapeEffect: "addedEffect", CopyShapeFormat: "copiedFormat", EditSlideText: "changedTextIn",
  EditTableCell: "editedTable", EditTableCells: "editedTable", MergeTableCells: "mergedCells",
  AddSlideChart: "addedChartTo", AddFormula: "addedFormula", AddLink: "addedLink",
  AddSlideImage: "addedImageTo", ReplaceImage: "replacedImage", CropImage: "croppedImage",
  AddTextBackdrop: "addedBackdrop", AddIcon: "addedIcon", RecolorIcon: "recoloredIcon",
  AddAudio: "addedAudio", AddVideo: "addedVideo", AddAnimation: "addedAnimation",
  MeasurePicture: { title: "measured", name: "image_path" },
  SaveDesignSystem: "savedDesignSystem",

  WebSearch: { title: "searchedTheWeb", show: "list" },
  WebFetch: { title: "read", kind: "aWebPage", show: "text" },
  HttpRequest: { title: "sentWebRequest", show: "text" },
  SearchImages: { title: "searchedImages", show: "list" },
  SearchLicensedImages: { title: "searchedImages", show: "list" },
  DownloadImage: { title: "downloaded", kind: "anImage", show: "picture" },
  ViewImage: { title: "viewed", kind: "anImage", show: "picture" },
  ViewPage: { title: "viewed", kind: "aPage" },
  OpenPage: { title: "opened", kind: "aWebPage" },
  GoBack: "wentBack", ReadPage: "readPage",
  ReadPageText: { title: "readPage", show: "text" },
  Screenshot: "tookScreenshot", Hover: "pointed", Scroll: "scrolled", WaitForPage: "waitedForPage",
  Tabs: "managedTabs", Copy: "copiedFromPage", Paste: "pasted", Click: "clicked", ClickAt: "clicked",
  Type: "typed",
  PressKey: { title: "pressedKey", name: "key" },
  FillForm: "filledForm", SelectOption: "choseOption", PageSteps: "didSteps", Drag: "dragged",
  AnswerDialog: "answeredDialog", UploadFile: "uploaded", SaveTable: "savedTable",
  SavePageAsPdf: "savedPage", RunPageScript: "ranPageScript",

  RunPython: { title: "ranCommand", name: "description", show: "text" },
  RunNode: { title: "ranCommand", name: "description", show: "text" },
  run_code_command: { title: "ranCommand", name: "description", show: "text" },
  apply_code_change: "changedFiles",
  RunScriptInBackground: { title: "startedScript", name: "description", show: "text" },
  RunCommandInBackground: { title: "startedCommand", name: "description", show: "text" },
  CheckBackgroundTask: { title: "checkedTask", show: "text" },
  Monitor: "watchedOutput", TaskStop: "stoppedTask",
  ListBackgroundTasks: { title: "listedBackgroundTasks", show: "list" },
  Wait: "setTimeToContinue", WaitUntil: "setTimeToContinue",
  WaitForEvent: { title: "continueOnEvent", name: "event_key", kind: "anEvent" },
  SignalEvent: { title: "signaled", name: "event_key", kind: "anEvent" },
  ListWakeUps: { title: "listedWaits", show: "list" },
  CancelWakeUp: "stoppedWaiting",
  Agent: (args) => ({ title: runsInBackground(args) ? "startedSubAgent" : "delegated", show: "text" }),
  CheckAgent: { title: "checkedSubAgent", show: "text" },
  ListAgents: { title: "listedSubAgents", show: "list" },
  DelegateToCode: { title: "sentToCode", name: "description", show: "text" },
  ReviewWork: { title: "askedReviewer", show: "list" },

  AskUserQuestion: { title: "askedQuestion", name: firstQuestion },
  AnswerQuestion: "answeredQuestion", EnterPlanMode: "planModeOn", ExitPlanMode: "proposedPlan",
  TaskCreate: { title: "createdTask", name: "content" },
  TaskUpdate: "updatedTask", TaskList: "listedTasks", Remember: "savedMemory",
  ListConversations: { title: "listedConversations", show: "list" },
  ReadConversation: { title: "readConversation", show: "list" },
  SendToConversation: "sentToConversation",
  SendUserFile: { title: "sent", kind: "theFiles" },
  PushNotification: { title: "sentNotification", name: "message" },
  React: "reacted", ShowInteractiveVisual: "madeVisual",

  Skill: "loadedSkill", ReadSkillFile: "read", ToolSearch: "searchedTools", UseTool: "usedTool",
  InstallPackage: { title: "askedToInstall", name: "package", kind: "aPackage" },
  WaitForMcpServers: "waitedForConnectors",
  FindConnector: { title: "lookedForConnector", name: "need", show: "list" },
  OfferConnector: "suggestedConnector", SaveConnectorFile: "downloadedConnectorFile",
  ListSecrets: { title: "listedSecrets", show: "list" },

  CreateScheduledTask: "draftedScheduledTask", EditScheduledTask: "proposedTaskChanges",
  ListScheduledTasks: { title: "listedScheduledTasks", show: "list" },
  PauseScheduledTask: "pausedScheduledTask", ResumeScheduledTask: "resumedScheduledTask",
  DeleteScheduledTask: "deletedScheduledTask", UpdateTaskNotes: "updatedTaskNotes",
  DraftWorkflow: "draftedWorkflow", ReviseWorkflow: "revisedWorkflow", TestWorkflow: "testedWorkflow",

  // Removed tools that saved conversations still hold.
  write_xlsx: "wrote", add_xlsx_chart: "addedChartTo", format_xlsx_cells: "edited",
  wake_on_task: "setTimeToContinue", wake_on_subagent: "setTimeToContinue",
};

export function basename(path: string): string {
  return path.split(/[/\\]/).pop() || path;
}

/** "a.png, b.png, c.png, +2 more": a bare count would hide what the call was about. */
export function listNames(names: string[]): string {
  const shown = names.slice(0, NAMES_SHOWN).join(phrase("comma"));
  return names.length > NAMES_SHOWN ? phrase("andMore", { names: shown, count: names.length - NAMES_SHOWN }) : shown;
}

function comparedFiles({ before, after }: Args): string | undefined {
  if (typeof before !== "string" || typeof after !== "string") return undefined;
  return phrase("both", { left: basename(before), right: basename(after) });
}

/** AskUserQuestion's first question; an older call asked one directly. */
function firstQuestion({ questions, question }: Args): string | undefined {
  const asked: unknown = Array.isArray(questions) ? (questions[0] as Args | undefined)?.question : question;
  if (typeof asked !== "string") return undefined;
  return Array.isArray(questions) && questions.length > 1 ? `${asked} (+${questions.length - 1})` : asked;
}

function nameIn(args: Args, field: string): string | undefined {
  const values = [args[field]].flat().filter((value): value is string => typeof value === "string" && value !== "");
  return listNames(FILE_ARGUMENTS.has(field) ? values.map(basename) : values) || undefined;
}

function rowOf(toolName: string, args: Args): ToolTitle | null {
  const names: Record<string, string> = CURRENT_NAMES;
  const id = Object.hasOwn(names, toolName) ? names[toolName] : toolName;
  if (!Object.hasOwn(TITLES, id)) return null;
  const row = TITLES[id];
  return typeof row === "function" ? row(args) : typeof row === "string" ? { title: row } : row;
}

/** What the tool's card holds: nothing for a title alone, "guess" for a tool with no row, whose
 * result has to say. */
export function toolCallShows(toolName: string, args: Args): Show | "guess" | undefined {
  const row = rowOf(toolName, args);
  return row ? row.show : "guess";
}

/** A finished call's title, in the past tense in English: "Changed text in" and "deck.pptx". A tool
 * with no row is a connector's, or one that was removed: "Used Notion" and "Search". */
export function toolCallTitle(toolName: string, args: Args): SummaryParts {
  const row = rowOf(toolName, args);
  const connector = row ? "" : connectorOfTool(toolName);
  const { title, name, kind = "aFile" }: ToolTitle = row
    ?? (connector ? { title: "usedConnector", name: () => connectorToolLabel(toolName) } : { title: "usedTool" });
  const [before, afterName] = phrase(title, { connector }).split("{name}");
  if (afterName === undefined) return { verb: before, object: null };
  // "Read {name}" needs a word there; "Searched the web: {name}" is whole without one.
  const [, verb, glue] = /^(.*?)(：|: | )$/.exec(before) ?? [before, before, ""];
  const found = typeof name === "function" ? name(args)
    : (name ? [name] : NAMED_BY).map((field) => nameIn(args, field)).find(Boolean);
  const object = found ?? (glue === " " ? phrase(kind) : null);
  return { verb, object, ...(object && glue !== " " && { glue }) };
}
