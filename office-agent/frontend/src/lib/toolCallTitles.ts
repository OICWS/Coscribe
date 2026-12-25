import en from "../locales/en/toolTitles.json";
import zh from "../locales/zh-CN/toolTitles.json";
import { area } from "./i18n";
import { runsInBackground } from "./taskCard";
import { connectorOfTool, connectorToolLabel } from "./toolLabels";
import CURRENT_NAMES from "./toolTitles.gen.json";
import type { SummaryParts } from "./transcriptGrouping";

type Args = Record<string, unknown>;
type Phrase = keyof typeof en;
const phrase = area(en, zh);

/** What a tool's calls are titled: a phrase of `locales/<language>/toolTitles.json`, alone or, when
 * NAMED_BY would find the wrong {name} for it, with the argument to name or a function that finds
 * it. `kind` stands in for a call that names nothing ("Read a web page"). */
interface ToolTitle {
  title: Phrase;
  name?: string | ((args: Args) => string | undefined);
  kind?: Phrase;
}

const NAMED_BY = ["path", "file_path", "paths", "query", "url", "description", "name"];
const FILE_ARGUMENTS = new Set(["path", "file_path", "paths", "source", "source_path", "image_path", "folder"]);
const NAMES_SHOWN = 3;

/** One row for every built-in tool: `toolCallTitles.test.ts` fails on a tool without one, so a
 * tool's own id can't reach a reader. */
const TITLES: Record<string, Phrase | ToolTitle | ((args: Args) => ToolTitle)> = {
  Read: "read", Write: "wrote", Edit: "edited", MultiEdit: "edited",
  CopyFile: { title: "copied", name: "source" },
  MoveFile: { title: "moved", name: "source" },
  DeleteFile: "deleted", FileInfo: "checked", ConvertFile: "converted",
  Glob: ({ path, pattern }) =>
    pattern && pattern !== "*" ? { title: "foundFiles", name: "pattern" }
      : path && path !== "." ? { title: "listed" } : { title: "listedFiles" },
  Grep: { title: "searchedFiles", name: "query" },
  RequestFolderAccess: { title: "askedForFolder", name: "folder" },
  ListArtifacts: "listedArtifacts",

  WriteDocument: "wrote", InsertDocumentText: "addedTextTo", ReplaceDocumentText: "changedTextIn",
  DeleteDocumentText: "deletedTextFrom", EditDocumentStructure: "edited", AddDocumentChart: "addedChartTo",
  AddDocumentImage: "addedImageTo",
  EmbedDocumentFile: { title: "embedded", name: "file_path" },
  InsertWordDesign: "addedDesignTo", ReadDocumentReview: "readReview", EditDocumentReview: "changedReview",
  AcceptTrackedChanges: "acceptedChanges", RejectTrackedChanges: "rejectedChanges",
  CheckDocument: "checked",
  CompareDocuments: { title: "compared", name: comparedFiles, kind: "twoVersions" },

  WriteCells: "wrote", EditSpreadsheet: "edited", RecalculateSpreadsheet: "recalculated",
  ShowSpreadsheetChart: "charted", WritePdf: "wrote", EditPdf: "edited",

  WritePresentation: "wrote", BuildPresentation: "builtDeck", PreviewSlides: "previewed",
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

  WebSearch: "searchedTheWeb",
  WebFetch: { title: "read", kind: "aWebPage" },
  HttpRequest: "sentWebRequest", SearchImages: "searchedImages", SearchLicensedImages: "searchedImages",
  DownloadImage: { title: "downloaded", kind: "anImage" },
  ViewImage: { title: "viewed", kind: "anImage" },
  ViewPage: { title: "viewed", kind: "aPage" },
  OpenPage: { title: "opened", kind: "aWebPage" },
  GoBack: "wentBack", ReadPage: "readPage", ReadPageText: "readPage", Screenshot: "tookScreenshot",
  Hover: "pointed", Scroll: "scrolled", WaitForPage: "waitedForPage", Tabs: "managedTabs",
  Copy: "copiedFromPage", Paste: "pasted", Click: "clicked", ClickAt: "clicked", Type: "typed",
  PressKey: { title: "pressedKey", name: "key" },
  FillForm: "filledForm", SelectOption: "choseOption", PageSteps: "didSteps", Drag: "dragged",
  AnswerDialog: "answeredDialog", UploadFile: "uploaded", SaveTable: "savedTable",
  SavePageAsPdf: "savedPage", RunPageScript: "ranPageScript",

  RunPython: { title: "ranCommand", name: "description" },
  RunNode: { title: "ranCommand", name: "description" },
  run_code_command: { title: "ranCommand", name: "description" },
  apply_code_change: "changedFiles",
  RunScriptInBackground: { title: "startedScript", name: "description" },
  RunCommandInBackground: { title: "startedCommand", name: "description" },
  CheckBackgroundTask: "checkedTask", Monitor: "watchedOutput", TaskStop: "stoppedTask",
  ListBackgroundTasks: "listedBackgroundTasks", Wait: "setTimeToContinue", WaitUntil: "setTimeToContinue",
  WaitForEvent: { title: "continueOnEvent", name: "event_key", kind: "anEvent" },
  SignalEvent: { title: "signaled", name: "event_key", kind: "anEvent" },
  ListWakeUps: "listedWaits", CancelWakeUp: "stoppedWaiting",
  Agent: (args) => ({ title: runsInBackground(args) ? "startedSubAgent" : "delegated" }),
  CheckAgent: "checkedSubAgent", ListAgents: "listedSubAgents",
  DelegateToCode: { title: "sentToCode", name: "description" },
  ReviewWork: "askedReviewer",

  AskUserQuestion: { title: "askedQuestion", name: firstQuestion },
  AnswerQuestion: "answeredQuestion", EnterPlanMode: "planModeOn", ExitPlanMode: "proposedPlan",
  TaskCreate: { title: "createdTask", name: "content" },
  TaskUpdate: "updatedTask", TaskList: "listedTasks", Remember: "savedMemory",
  ListConversations: "listedConversations", ReadConversation: "readConversation",
  SendToConversation: "sentToConversation",
  SendUserFile: { title: "sent", kind: "theFiles" },
  PushNotification: { title: "sentNotification", name: "message" },
  React: "reacted", ShowInteractiveVisual: "madeVisual",

  Skill: "loadedSkill", ReadSkillFile: "read", ToolSearch: "searchedTools", UseTool: "usedTool",
  InstallPackage: { title: "askedToInstall", name: "package", kind: "aPackage" },
  WaitForMcpServers: "waitedForConnectors",
  FindConnector: { title: "lookedForConnector", name: "need" },
  OfferConnector: "suggestedConnector", SaveConnectorFile: "downloadedConnectorFile",
  ListSecrets: "listedSecrets",

  CreateScheduledTask: "draftedScheduledTask", EditScheduledTask: "proposedTaskChanges",
  ListScheduledTasks: "listedScheduledTasks", PauseScheduledTask: "pausedScheduledTask",
  ResumeScheduledTask: "resumedScheduledTask", DeleteScheduledTask: "deletedScheduledTask",
  UpdateTaskNotes: "updatedTaskNotes", DraftWorkflow: "draftedWorkflow", ReviseWorkflow: "revisedWorkflow",
  TestWorkflow: "testedWorkflow",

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

/** A finished call's title, in the past tense in English: "Changed text in" and "deck.pptx". A tool
 * with no row is a connector's, or one that was removed: "Used Notion" and "Search". */
export function toolCallTitle(toolName: string, args: Args): SummaryParts {
  const names: Record<string, string> = CURRENT_NAMES;
  const id = Object.hasOwn(names, toolName) ? names[toolName] : toolName;
  const row = Object.hasOwn(TITLES, id) ? TITLES[id] : undefined;
  const connector = row ? "" : connectorOfTool(toolName);
  const { title, name, kind = "aFile" }: ToolTitle =
    typeof row === "function" ? row(args) : typeof row === "string" ? { title: row }
      : row ?? (connector ? { title: "usedConnector", name: () => connectorToolLabel(toolName) } : { title: "usedTool" });
  const [before, afterName] = phrase(title, { connector }).split("{name}");
  if (afterName === undefined) return { verb: before, object: null };
  // "Read {name}" needs a word there; "Searched the web: {name}" is whole without one.
  const [, verb, glue] = /^(.*?)(：|: | )$/.exec(before) ?? [before, before, ""];
  const found = typeof name === "function" ? name(args)
    : (name ? [name] : NAMED_BY).map((field) => nameIn(args, field)).find(Boolean);
  const object = found ?? (glue === " " ? phrase(kind) : null);
  return { verb, object, ...(object && glue !== " " && { glue }) };
}
