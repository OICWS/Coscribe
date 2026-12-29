import { editableMessageId, type UserRow } from "./lib/messageActions";
import { navCopy } from "./lib/navigationCopy";
import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { ThreadIdContext } from "./components/threadContext";
import { HomeGreeting, InvestigationHandoff } from "./components/EmptyState";
import { ChatLog } from "./components/ChatLog";
import { Composer, type ComposerSendPayload } from "./components/Composer";
import { EnvironmentPicker } from "./components/EnvironmentPicker";
import { useMemoryDock, WorkspaceMemoryPanel, WorkspaceRuleScope } from "./components/environment";
import { ModePill } from "./components/ModePill";
import { isElectron, onBrowserAgent, onShowShortcuts } from "./lib/electron";
import { useAppearance } from "./lib/appearance";
import {
  type ComposerAction,
  type MenuCommand,
  onMenuCommand,
  requestComposerAction,
  requestFindStep,
} from "./lib/menuCommands";
import { FindInPage } from "./components/FindInPage";
import { DRAWS_TITLE_BAR, useTitleBarColors } from "./lib/titleBar";
import { EffortPicker, type Effort } from "./components/EffortPicker";
import { ModelPicker } from "./components/ModelPicker";
import { BrowserPanel, type BrowserCapture } from "./components/BrowserPanel";
import { NAV_RAIL_EXPANDED_WIDTH, NavRail, type NavMode } from "./components/NavRail";
import type { PptxShapeCapture } from "./components/PptxShapeOverlay";
import { RunBreadcrumb, TaskPageBreadcrumb } from "./components/RunBreadcrumb";
import { RunPanel } from "./components/RunPanel";
import { ScheduledTaskModal } from "./components/ScheduledTaskModal";
import { rememberSavedSkill, SettingsModal, type SettingsCategory } from "./components/settings";
import { ConversationConnection } from "./components/ConversationConnection";
import { ShortcutsDialog } from "./components/ShortcutsDialog";
import { BackgroundTasksPanel } from "./components/BackgroundTasksPanel";
import { SideChatPanel } from "./components/SideChatPanel";
import { saveReceipt } from "./lib/saveNotice";
import { ViewerPanel } from "./components/ViewerPanel";
import { PlanPanel } from "./components/PlanPanel";
import { FilesPanel } from "./components/files";
import { liveDeck } from "./lib/draftPages";
import { deliveryEvidence } from "./lib/taskDeliverables";
import { TaskPanel } from "./components/TaskPanel";
import { usePlanState } from "./lib/planState";
import { PanelDock } from "./components/dock";
import { PanelToggles, useTaskDetailsPreference } from "./components/dock";
import { NoticeStack } from "./components/NoticeStack";
import { useChatNotices } from "./components/chatNotices";
import { draftCardsFrom } from "./components/workflow";
import { usePinnedItems } from "./lib/toolbarItems";
import { PANEL_IDS, PANEL_TITLES, type PanelId } from "./lib/dockLayout";
import { docDraftNotices } from "./components/docDraftNotices";
import { useOpenFile, ViewerAdopted } from "./lib/useOpenFile";
import { isViewable, type FilePlace } from "./lib/viewers";
import { useCommentSender } from "./lib/commentReplies";
import { artifactActions } from "./lib/artifacts";
import { useArtifactStart } from "./lib/useArtifactStart";
import { appCommand, useClearToNewChat, useSlashCommands } from "./lib/useCommandMenu";
import { forkAndOpen } from "./lib/forkThread";
import { useDoctor } from "./components/DoctorCard";
import { useOnboarding } from "./components/onboarding";
import { ArtifactsPage } from "./components/artifacts";
import { ContextRing, SessionsPage } from "./components/sessions";
import { useSteerNotes, type ComposerDraft } from "./lib/steerNotes";
import { BackgroundTasks, DetachScript, OpenConnector, OpenDesignSystem, QuestionActionsContext, questionActions, SteerActionsContext, useSendRecovery, ViewFile } from "./components/chatlog/index";
import { canOpenPanelWindows, focusPanelWindow, usePanelWindows } from "./lib/panelWindows";
import { WorkflowDraftPage } from "./components/workflow";
import { useRunWorkflow, WorkflowRunView, type WorkflowAnswer } from "./components/workflow";
import { PageHeader, TitleBar } from "./components/AppHeader";
import { ThreadHeader } from "./components/ThreadHeader";
import {
  answerWorkflowStep,
  getScheduledTasks,
  investigateWorkflowRun,
  retryWorkflowRun,
  stopWorkflowRun,
  patchScheduledTask,
  type WorkflowDraftResult,
} from "./lib/rest";
import { changesBackgroundTasks } from "./lib/backgroundTasks";
import { useRunningBackgroundTasks } from "./lib/useRunningBackgroundTasks";
import { useInvestigationHandoff } from "./lib/useInvestigationHandoff";
import { useThreadList } from "./lib/useThreadList";
import { shortLabel } from "./lib/threadStatus";
import {
  goToThread,
  readPage,
  SCHEDULED_THREAD_PREFIX,
  showChat,
  showScheduled,
  startNewThread,
  THREAD_CHANGE_EVENT, useFreshThread,
} from "./lib/nav";
import { latestRun, taskForThread } from "./lib/runLabels";
import { describeSchedule } from "./lib/scheduleLabels";
import { useSessionSignals } from "./lib/sessionSignals";
import type { WorkflowDraftEntry } from "./lib/transcriptGrouping";
import { EMPTY_WORKFLOW } from "./lib/workflowEdit";
import { recordKey, workflowProgress, workflowRunLabel } from "./lib/workflowProgress";
import { connect, resolveThreadId, type AgentSocket, type ConnectionStatus } from "./lib/ws";
import { cardAnswers } from "./components/folderActions";
import { runTaskAndOpen } from "./lib/runTask";
import { chatReducer, initialChatState, TASK_DRAFT_SAVED_PREFIX, type LogItem } from "./state/reducer";
import type { ApprovalScope } from "./types/session";
import type { ScheduledRun, ScheduledTask } from "./types/settings";
import type { StepRecord, Workflow } from "./types/workflow";

type TaskDraftItem = Extract<LogItem, { kind: "task_draft" }>;

type ConversationPanel = Exclude<PanelId, "task">;

function App() {
  const [state, dispatch] = useReducer(chatReducer, initialChatState);
  const socketRef = useRef<AgentSocket | null>(null);
  const [threadId, setThreadId] = useState(resolveThreadId);
  const [handingOff, beginInvestigationHandoff] = useInvestigationHandoff(threadId, state.items.length > 0);
  useSessionSignals(threadId, state.turnInFlight, state.items);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsCategory, setSettingsCategory] = useState<SettingsCategory | undefined>(undefined);
  // What the category opens on: a design system ("new" or its id) or a connector, else its list.
  const [settingsStart, setSettingsStart] = useState<string | null>(null);
  const showSettings = (category: SettingsCategory, start: string | null) => { setSettingsCategory(category); setSettingsStart(start); setSettingsOpen(true); };
  // Find in page: null while closed; bumped to refocus an open one.
  const [findKey, setFindKey] = useState<number | null>(null);
  const [pendingComposerAction, setPendingComposerAction] = useState<ComposerAction | null>(null);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  // Which panels are open is remembered per conversation: each one's
  // sub-agents and browsing are its own. Where they sit is PanelDock's.
  const [panelsByThread, setPanelsByThread] = useState<Record<string, ConversationPanel[]>>({});
  const openPanels = panelsByThread[threadId] ?? [];
  // The file each conversation's viewer shows.
  const [viewerFiles, setViewerFiles] = useState<Record<string, string>>({});
  // Which file it is for, so another conversation's viewer never opens at it.
  const [viewerAt, setViewerAt] = useState<{ file: string; at: FilePlace }>();
  const placeIn = (file: string) => (viewerAt?.file === `${threadId}:${file}` ? viewerAt.at : undefined);
  const viewerFile = openPanels.includes("viewer") ? viewerFiles[threadId] : undefined;
  const opened = useOpenFile(threadId, viewerFile, openPanels.includes("files"));
  const setPanelOpen = (panel: ConversationPanel, open: boolean, thread = threadIdRef.current) =>
    setPanelsByThread((panels) => {
      const list = (panels[thread] ?? []).filter((p) => p !== panel);
      return { ...panels, [thread]: open ? [...list, panel] : list };
    });
  const togglePanel = (panel: ConversationPanel) =>
    setPanelsByThread((panels) => {
      const current = threadIdRef.current;
      const list = panels[current] ?? [];
      return { ...panels, [current]: list.includes(panel) ? list.filter((p) => p !== panel) : [...list, panel] };
    });
  const [subAgentsTick, setSubAgentsTick] = useState(0);
  const [subAgentFocus, setSubAgentFocus] = useState<{ threadId: string; taskId: string } | null>(null);
  // Set by BrowserPanel's "Send to chat" (an element it picked, screenshot
  // + a short description) -- Composer watches this prop and appends it to
  // its own pendingImages the moment it changes, same "external image
  // arrives, composer adopts it" shape a drag-and-drop would use, just
  // driven by a prop instead of a DOM event. Cleared right back to null
  // after handing it off so the same capture can't be re-applied on an
  // unrelated future re-render.
  const [pendingBrowserCapture, setPendingBrowserCapture] = useState<BrowserCapture | null>(null);
  // Same pattern, for a shape clicked in a pptx preview (ChatLog.tsx's
  // PptxShapeOverlay) instead of an element picked in the Browser panel.
  const [pendingPptxCapture, setPendingPptxCapture] = useState<PptxShapeCapture | null>(null);
  // Same pattern again, for SkillsTab's "Create a skill" prefilling the
  // composer's own text (not an image) -- see onCreateSkill below.
  const [pendingComposerDraft, setPendingComposerDraft] = useState<ComposerDraft | null>(null);
  const pendingSends = useSendRecovery(setPendingComposerDraft, dispatch);
  const [composerHasDraft, setComposerHasDraft] = useState(false);
  const artifactStart = useArtifactStart(threadId);
  const [navMode, setNavMode] = useState<NavMode>(() => (readPage().view === "scheduled" ? "run" : "create"));
  const [pageView, setPageView] = useState(() => readPage().view);
  const artifactsOpen = pageView === "artifacts";
  // Not persisted -- a per-page-load convenience, not a remembered
  // setting. Pinned, the rail takes layout space instead of overlaying
  // the header (see the column's paddingLeft below); hover-expanded it
  // still floats over the content.
  const [navPinned, setNavPinned] = useState(false);
  const [pinnedItems, setPinnedItems] = usePinnedItems();
  // Which task Scheduled mode shows the page for (null = the portal) --
  // an id, not a copy of the task, so it always reads the latest list.
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(() => readPage().task);
  // A workflow step to open on the task page -- set by a run's "Edit step".
  const [focusStepId, setFocusStepId] = useState<string | null>(null);
  // null = closed. { task: null } = create. { task } = editing that task.
  // `draftId` marks a create prefilled from a model's draft in chat,
  // whose outcome goes back to the model as the tool's answer.
  const [scheduledTaskModal, setScheduledTaskModal] = useState<{
    task: ScheduledTask | null;
    draft?: TaskDraftItem;
    newWorkflow?: Workflow;
    initialName?: string;
    initialEnvironment?: string | null;
    fromDraft?: string;
    fromThread?: string;
  } | null>(null);
  // A workflow being drafted from a conversation, shown in place of the
  // Scheduled page until it's saved, discarded or navigated away from.
  const [workflowDraft, setWorkflowDraft] = useState<{
    threadId: string;
    threadTitle: string;
    nameHint: string;
    initial?: WorkflowDraftResult;
    environment: string | null;
    /** Proposed changes to this saved task's workflow. */
    revision?: { triggerId: string; changes: string[] };
    /** The conversation draft under review. */
    draftId?: string;
  } | null>(null);
  // One shared copy for the sidebar, portal, task page and run header --
  // REST mutations don't flow through the websocket, so every mutation
  // calls refreshScheduledTasks itself.
  const [scheduledTasks, setScheduledTasks] = useState<ScheduledTask[]>([]);
  const refreshScheduledTasks = useCallback(() => {
    getScheduledTasks()
      .then(setScheduledTasks)
      .catch(() => {});
  }, []);
  const [commands, refreshCommands] = useSlashCommands(state.turnTick);
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>("connecting");
  const { threads, setThreads, unavailable: threadsUnavailable, refresh: refreshThreads } = useThreadList();
  const renameThreadLocally = useCallback((id: string, title: string) => {
    setThreads((prev) => prev?.map((t) => (t.thread_id === id ? { ...t, preview: title } : t)) ?? prev);
  }, []);
  const [connectionAttempt, setConnectionAttempt] = useState(0);

  // Global "?" to open the shortcuts help, same "ignore while typing"
  // guard ModelPicker's own number-key handler uses -- otherwise typing a
  // literal "?" into the composer or an editing textarea would pop the
  // dialog instead of inserting the character.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "?") return;
      const tag = (event.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      event.preventDefault();
      setShortcutsOpen(true);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    if (isElectron()) onShowShortcuts(() => setShortcutsOpen(true));
  }, []);

  // The desktop menu's File/Edit items; Ctrl+F does Find in a plain
  // browser too, where there's no menu to carry the shortcut.
  const menuHandler = useRef<(command: MenuCommand) => void>(() => {});
  // Off a conversation, Ctrl+F is left to the browser's own find.
  const findAvailable = useRef(false);
  useEffect(() => onMenuCommand((command) => menuHandler.current(command)), []);
  useEffect(() => {
    if (isElectron()) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (!findAvailable.current) return;
      if ((event.ctrlKey || event.metaKey) && !event.shiftKey && event.key.toLowerCase() === "f") {
        event.preventDefault();
        menuHandler.current("find");
      } else if (event.key === "F3") {
        event.preventDefault();
        menuHandler.current(event.shiftKey ? "find-previous" : "find-next");
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);

  // Automation can keep running after the user switches conversations.
  // An unscoped request comes from a link the user opened in the app.
  useEffect(
    () =>
      onBrowserAgent((payload) => {
        if (!payload.open || (payload.threadId && payload.threadId !== threadIdRef.current)) return;
        setPanelOpen("browser", true, payload.threadId);
      }),
    [],
  );

  useTitleBarColors();

  const threadIdRef = useRef(threadId);
  threadIdRef.current = threadId;
  useEffect(() => {
    const syncFromUrl = () => {
      const id = resolveThreadId();
      const page = readPage();
      setNavMode(page.view === "scheduled" ? "run" : "create");
      setPageView(page.view);
      setSelectedTaskId(page.task);
      setWorkflowDraft(null);
      setFocusStepId(null);
      if (id === threadIdRef.current) return;
      dispatch({ type: "local_switch_thread" });
      setThreadId(id);
    };
    window.addEventListener(THREAD_CHANGE_EVENT, syncFromUrl);
    window.addEventListener("popstate", syncFromUrl);
    return () => {
      window.removeEventListener(THREAD_CHANGE_EVENT, syncFromUrl);
      window.removeEventListener("popstate", syncFromUrl);
    };
  }, []);

  useEffect(() => {
    const handleStatus = (status: ConnectionStatus) => {
      setConnectionStatus(status);
      // A fresh (re)connect gets its own fresh "state"+"history" pair --
      // anything queued against the *previous* connection's already-seen
      // history is now stale and must wait for the new one instead.
      if (status !== "open") {
        pendingSends.disconnected(threadId);
        dispatch({ type: "local_connection_reset" });
      }
    };
    const socket = connect(
      `${threadId}?identity=1&pages=1`,
      (event) => {
        pendingSends.receive(threadId, event, threadIdRef.current === threadId);
        if (event.type === "skill_saved") void rememberSavedSkill(event.name, event.slug);
        if (event.type === "thread_titled") {
          renameThreadLocally(threadId, event.title);
          return;
        }
        if (changesBackgroundTasks(event)) setSubAgentsTick((tick) => tick + 1);
        if (event.type === "subagents_changed" || event.type === "background_tasks_changed") return;
        if (event.type === "approval_required" && event.subagent_id) {
          // Its approval card lives in the Background tasks panel.
          setSubAgentFocus({ threadId, taskId: event.subagent_id });
          setPanelOpen("background", true);
          return;
        }
        if (event.type !== "workflow_step") {
          dispatch(event);
          return;
        }
        // Step records live on the task list's run; patch it in place so
        // the run view follows each step without waiting for a poll.
        setScheduledTasks((tasks) =>
          tasks.map((task) => ({
            ...task,
            runs: task.runs.map((run) => {
              if (run.run_id !== event.run_id) return run;
              const key = recordKey(event.record.step_id, event.record.iteration);
              const same = (step: StepRecord) => recordKey(step.step_id, step.iteration) === key;
              const steps = run.steps.some(same)
                ? run.steps.map((step) => (same(step) ? event.record : step))
                : [...run.steps, event.record];
              return { ...run, steps };
            }),
          })),
        );
      },
      handleStatus,
    );
    socketRef.current = socket;
    return () => socket.close();
  }, [threadId, renameThreadLocally, connectionAttempt, pendingSends]);

  // A new conversation's summary and title become available after its first turn.
  useEffect(() => {
    refreshThreads();
  }, [state.turnTick, refreshThreads]);

  const current = threads?.find((t) => t.thread_id === threadId);
  const sessionLabel = (current && shortLabel(current.preview)) || navCopy("newSession");

  // A scheduled run's own conversation (see tools/bookkeeping/scheduled_tasks.py's
  // run_thread_id): gets the "Scheduled / <task>" breadcrumb instead of
  // ThreadHeader, and the sidebar stays on the task list.
  const isScheduledTaskThread = threadId.startsWith(SCHEDULED_THREAD_PREFIX);
  const threadTask = isScheduledTaskThread ? taskForThread(scheduledTasks, threadId) : null;
  const threadRun = threadTask?.runs.find((r) => r.thread_id === threadId) ?? null;
  const threadWorkflow = useRunWorkflow(threadTask, threadRun);
  const plans = usePlanState(state.items, (m) => socketRef.current?.send(m), dispatch, () => setPanelOpen("plan", true));
  const { conversationView } = useAppearance();
  const onHome =
    (useFreshThread(threadId, state.historyReceived) || state.historyReceived) &&
    state.items.length === 0 &&
    state.olderItems.length === 0 &&
    !state.turnInFlight &&
    !handingOff &&
    !isScheduledTaskThread &&
    threadWorkflow === null &&
    !viewerFile; // the start page has no panels, so a file opened into a new conversation would not show
  const [taskPanelWanted, chooseTaskPanel] = useTaskDetailsPreference(threadId);
  const taskPanelShown =
    navMode === "create" &&
    taskPanelWanted &&
    (threadWorkflow !== null || (state.historyReceived && (state.items.length > 0 || state.olderItems.length > 0)));
  const finishedToolCalls = state.items.filter((item) => item.kind === "tool" && item.result !== undefined).length;
  const toggleTaskPanel = () => {
    if (poppedOut.includes("task")) {
      focusPanelWindow("task");
      return;
    }
    chooseTaskPanel(!taskPanelShown);
  };
  const selectedTask = scheduledTasks.find((t) => t.trigger_id === selectedTaskId) ?? null;
  // Browser and Background tasks belong to a conversation, not the Scheduled pages.
  const inConversation = navMode === "create" && !onHome && !artifactsOpen && pageView !== "sessions";
  const subAgents = useRunningBackgroundTasks(threadId, subAgentsTick, inConversation, state.turnInFlight);

  findAvailable.current = inConversation;
  menuHandler.current = (command) => {
    if (command === "new-session" || command === "close-session") startNewThread();
    else if (command === "settings") setSettingsOpen(true);
    else if (command === "find") {
      if (inConversation) setFindKey((key) => (key ?? 0) + 1);
    } else if (command === "find-next" || command === "find-previous") {
      if (!inConversation) return;
      if (findKey === null) setFindKey(1);
      else requestFindStep(command === "find-next" ? 1 : -1);
    } else if (navMode === "create") requestComposerAction(command);
    else {
      // From a Scheduled page: back to the conversation, whose composer
      // then takes the action.
      setPendingComposerAction(command);
      showChat();
    }
  };

  useEffect(() => {
    if (!pendingComposerAction || navMode !== "create") return;
    requestComposerAction(pendingComposerAction);
    setPendingComposerAction(null);
  }, [pendingComposerAction, navMode]);

  useEffect(() => setFindKey(null), [threadId]);
  const showingScheduled = navMode === "run" || isScheduledTaskThread;

  useEffect(() => {
    refreshScheduledTasks();
  }, [state.turnTick, refreshScheduledTasks]);

  // Runs start and finish in the background (the poller, or Run now), so
  // while anything Scheduled is on screen the list is re-read on a timer
  // -- quickly while a run is in progress, slowly otherwise.
  const anyRunInProgress = scheduledTasks.some((t) => latestRun(t)?.status === "running");
  useEffect(() => {
    if (!showingScheduled) return;
    const interval = setInterval(refreshScheduledTasks, anyRunInProgress ? 3000 : 15000);
    return () => clearInterval(interval);
  }, [showingScheduled, anyRunInProgress, refreshScheduledTasks]);

  /** A sidebar row / portal card click: straight to the task's latest run
   * (its conversation), or to the task's page if it has never run. */
  const openScheduledTask = (task: ScheduledTask) => {
    const run = latestRun(task);
    if (run) {
      goToThread(run.thread_id);
      return;
    }
    showScheduled(task.trigger_id);
  };

  // A task made from this conversation works in the conversation's folder.
  const threadEnvironment = state.environment;
  const clearToNewChat = useClearToNewChat(threadId, threadEnvironment, socketRef, sessionLabel, (message) => dispatch({ type: "local_error", message }));
  const doctor = useDoctor((page) => showSettings(page, null));
  useOnboarding(showSettings, settingsOpen, setPendingComposerDraft, state.historyReceived ? state.model : null);

  const startWorkflowDraft = (nameHint: string) => {
    setWorkflowDraft({ threadId, threadTitle: sessionLabel, nameHint, environment: threadEnvironment });
    setScheduledTaskModal(null);
    setNavMode("run");
  };

  const reviewWorkflowDraft = (entry: WorkflowDraftEntry) => {
    setWorkflowDraft({
      threadId,
      threadTitle: sessionLabel,
      nameHint: entry.name,
      initial: { name: entry.name, workflow: entry.workflow, notes: entry.notes },
      environment: entry.environment ?? threadEnvironment,
      revision: entry.triggerId ? { triggerId: entry.triggerId, changes: entry.changes } : undefined,
      draftId: entry.draftId ?? undefined,
    });
    setScheduledTaskModal(null);
    setNavMode("run");
  };

  const draftCards = draftCardsFrom(scheduledTasks, state.workflowTest, {
    testAgain: state.turnInFlight ? undefined : (entry) => sendRaw(`Test the workflow draft ${entry.draftId} again.`),
    openTask: (task) => showScheduledTaskPage(task),
  });

  const leaveWorkflowDraft = () => {
    const draftThread = workflowDraft?.threadId;
    if (draftThread && draftThread !== threadId) goToThread(draftThread);
    else showChat();
  };

  const showScheduledTaskPage = (task: ScheduledTask | null) => showScheduled(task?.trigger_id ?? null);

  const editWorkflowStep = (task: ScheduledTask, stepId: string) => {
    showScheduledTaskPage(task);
    setFocusStepId(stepId);
  };

  const retryWorkflow = async (task: ScheduledTask, run: ScheduledRun, stepId?: string) => {
    const error = await retryWorkflowRun(task.trigger_id, run.run_id, stepId);
    refreshScheduledTasks();
    return error;
  };

  const answerWorkflow = async (task: ScheduledTask, run: ScheduledRun, ...answer: WorkflowAnswer) => {
    const error = await answerWorkflowStep(task.trigger_id, run.run_id, answer[0], answer[1], answer[2], run.pdf_approval?.pause_id);
    refreshScheduledTasks();
    return error;
  };

  const stopWorkflow = async (task: ScheduledTask, run: ScheduledRun) => {
    const error = await stopWorkflowRun(task.trigger_id, run.run_id);
    refreshScheduledTasks();
    return error;
  };

  const investigateWorkflow = async (task: ScheduledTask, run: ScheduledRun, model: string | null) => {
    const origin = window.location.href;
    const result = await investigateWorkflowRun(task.trigger_id, run.run_id, model);
    if ("error" in result) return result.error;
    if (window.location.href !== origin) return null;
    beginInvestigationHandoff(result.thread_id);
    goToThread(result.thread_id);
    return null;
  };

  const runTaskNow = (task: ScheduledTask, inputs?: Record<string, unknown>) => runTaskAndOpen(task, inputs, refreshScheduledTasks);

  /** "Create with coscribe": a fresh chat, pre-seeded so the model knows
   * the goal is a task -- it drafts one (create_scheduled_task) once it
   * has what it needs, and the draft comes back here for review. */
  const createTaskWithCoscribe = () => {
    startNewThread();
    setPendingComposerDraft({ text: navCopy("draftTask") });
  };

  const onReviewTaskDraft = (item: TaskDraftItem) => {
    const existing = item.draft.trigger_id
      ? (scheduledTasks.find((task) => task.trigger_id === item.draft.trigger_id) ?? null)
      : null;
    setScheduledTaskModal({ task: existing, draft: item, initialEnvironment: threadEnvironment });
  };

  const saveWorkflowRevision = async (triggerId: string, workflow: Workflow, fromDraft = workflowDraft?.draftId) => {
    if (!scheduledTasks.some((t) => t.trigger_id === triggerId)) return navCopy("missingTask");
    const result = await patchScheduledTask(triggerId, { workflow, ...(fromDraft ? { from_draft: fromDraft } : {}) });
    if ("error" in result) return result.error;
    refreshScheduledTasks();
    if (workflowDraft) showScheduledTaskPage(result);
    return null;
  };

  const saveWorkflowDraft = async (entry: WorkflowDraftEntry) => {
    if (entry.triggerId) return saveWorkflowRevision(entry.triggerId, entry.workflow, entry.draftId ?? undefined);
    setScheduledTaskModal({ task: null, newWorkflow: entry.workflow, initialName: entry.name, initialEnvironment: entry.environment ?? threadEnvironment, fromDraft: entry.draftId ?? undefined, fromThread: threadId });
    return null;
  };

  const onDismissTaskDraft = (item: TaskDraftItem) => {
    dispatch({ type: "local_task_draft_resolved", id: item.id, status: "dismissed" });
    socketRef.current?.send({
      type: "question_response",
      id: item.id,
      answer: "The user dismissed the draft without saving it.",
    });
  };

  const onTaskSaved = (task: ScheduledTask) => {
    refreshScheduledTasks();
    if (scheduledTaskModal?.newWorkflow) showScheduledTaskPage(task);
    const draft = scheduledTaskModal?.draft;
    if (!draft) return;
    dispatch({ type: "local_task_draft_resolved", id: draft.id, status: "saved", savedName: task.name });
    socketRef.current?.send({
      type: "question_response",
      id: draft.id,
      answer: `${TASK_DRAFT_SAVED_PREFIX} as scheduled task "${task.name}" (${describeSchedule(task.schedule)}). They may have edited it before saving.`,
    });
  };

  const onNavModeChange = (mode: NavMode) => {
    if (mode === "run") {
      showScheduledTaskPage(null);
      return;
    }
    // Leaving Scheduled from a run's conversation goes back to chatting,
    // not to that run's thread under a different sidebar.
    if (isScheduledTaskThread) {
      const recent = threads?.[0];
      if (recent) goToThread(recent.thread_id);
      else startNewThread();
      return;
    }
    showChat();
  };

  // Mode commands change state without adding a chat bubble.
  const sendRaw = (text: string) => {
    if (!text.startsWith("/")) return onSend({ displayText: text, outgoingText: text, isInstant: false });
    if (state.compaction?.status !== "running") socketRef.current?.send({ type: "user_message", text });
  };

  const onSend = (payload: ComposerSendPayload) => {
    if (!state.historyReceived || state.compaction?.status === "running") return false;
    const local = appCommand(payload.displayText, { saveworkflow: startWorkflowDraft, fork: onFork, clear: clearToNewChat, doctor: doctor.run });
    if (local) return local();
    const socket = socketRef.current;
    if (!socket?.canSend()) return false;
    if (payload.displayText.trim().toLowerCase() === "/stop") {
      // Reaches the running turn directly instead of queuing behind it (session.py's request_stop()).
      dispatch({ type: "local_user_message", text: payload.displayText, instant: true });
      onStop();
      return;
    }
    if (!payload.isInstant && opened.problem) {
      onLocalError(opened.problem);
      return false;
    }
    const open_file = payload.isInstant ? undefined : opened.file;
    // A typed message leaves the card open and the turn waiting on it; dismissing it lets the message run.
    if (pendingQuestion) onAnswerQuestion(pendingQuestion.id, null);
    // A send and its optimistic row belong to this already-received replay.
    const requestId = crypto.randomUUID();
    if (!payload.isInstant) pendingSends.remember(threadId, requestId, payload);
    socket.send({ type: "user_message", request_id: requestId, text: payload.outgoingText, images: payload.images, open_file, ...artifactStart.take(payload.displayText) });
    dispatch({
      type: "local_user_message", requestId, text: payload.displayText, instant: payload.isInstant,
      images: payload.images, files: payload.files, openFile: open_file,
    });
    if (payload.outgoingText.trim().toLowerCase() === "/compact") dispatch({ type: "local_compact_started", startedAt: Date.now() });
  };

  const onSendComment = useCommentSender(threadId, state.items, state.turnInFlight, (text) => onSend({ displayText: text, outgoingText: text, isInstant: false }));

  const steers = useSteerNotes(state, dispatch, (message) => socketRef.current?.send(message), setPendingComposerDraft, onSend);
  const { steer: onSteer, stop: onStop, stopping } = steers;

  const target = (row: UserRow) => {
    const socket = socketRef.current;
    if (!socket?.canSend() || !state.historyReceived || !state.viewId || state.turnInFlight) return;
    const messageId = editableMessageId(state.items.filter(item => item.kind === "user"), row);
    if (messageId) return { socket, messageId, viewId: state.viewId };
  };

  const onEditMessage = (row: UserRow, text: string) => {
    const selected = target(row);
    if (!selected) return;
    const { socket, messageId, viewId } = selected;
    const requestId = crypto.randomUUID();
    socket.send({ type: "edit_message", view_id: viewId, message_id: messageId, request_id: requestId, text });
    dispatch({ type: "local_edit_message", messageId, viewId, requestId, turnIndex: row.turnIndex, text });
  };

  const onRewindMessage = (row: UserRow, draft: ComposerDraft) => {
    const selected = target(row);
    if (!selected) return;
    const { socket, messageId, viewId } = selected;
    socket.send({ type: "rewind_message", view_id: viewId, message_id: messageId });
    dispatch({ type: "local_rewind_message", messageId, viewId, turnIndex: row.turnIndex });
    setPendingComposerDraft(draft);
  };

  const onLocalError = (message: string) => dispatch({ type: "local_error", message });
  const onFork = (name: string) => forkAndOpen(threadId, current?.preview || sessionLabel, name, refreshThreads, onLocalError);

  const onApprove = (id: string, approved: boolean, scope?: ApprovalScope) => {
    dispatch({ type: "local_approval_resolved", id, approved });
    socketRef.current?.send({ type: "approval_response", id, approved, ...(scope ? { scope } : {}) });
  };

  const onDetachScript = (script: string) => socketRef.current?.send({ type: "detach_command", script });

  const onAnswerQuestion = (id: string, answers: (string | null)[] | null) => {
    dispatch({ type: "local_question_answered", id, answers });
    socketRef.current?.send(
      answers ? { type: "question_response", id, answers } : { type: "question_response", id, dismissed: true },
    );
  };
  const cardActions = questionActions((text) => onSend({ displayText: text, outgoingText: text, isInstant: false }), onAnswerQuestion);
  const pendingQuestion = state.items.findLast((item): item is Extract<LogItem, { kind: "question" }> => item.kind === "question" && item.status === "pending");

  const onSwitchModel = (model: string) => socketRef.current?.send({ type: "switch_model", model });
  const onSetEffort = (effort: Effort) =>
    socketRef.current?.send({ type: "switch_model", model: state.model, effort });

  const onLoadOlderMessages = () => {
    const socket = socketRef.current;
    if (state.olderStatus !== "idle" || !socket?.canSend()) return;
    dispatch({ type: "local_request_older_messages" });
    socket.send({ type: "load_older_messages", page_cursor: state.pageCursor });
  };

  const onSetEnvironment = (environment: string, revision?: string) => socketRef.current?.send({ type: "set_environment", environment, revision });
  const onBrowserPanelCapture = (capture: BrowserCapture) => setPendingBrowserCapture(capture);
  const onPptxShapePicked = (capture: PptxShapeCapture) => setPendingPptxCapture(capture);

  /** Create mode, because the composer only renders there; the command is prefilled, not sent,
   * so the user can add context before sending. */
  const onCreateSkill = () => {
    setSettingsOpen(false);
    showChat();
    setPendingComposerDraft({ text: "/skill-creator " });
  };

  const memory = useMemoryDock(threadId, state.environment, state.workspaceRoot, state.historyReceived && navMode === "create" && !artifactsOpen && pageView !== "sessions" && !isScheduledTaskThread, openPanels.includes("memory"), () => setPanelOpen("memory", true));
  const closeMemory = () => { memory.setDialog(null); setPanelOpen("memory", false); };
  const closePanel = (panel: PanelId) => {
    if (panel === "memory" && memory.requestClose()) return;
    if (panel === "task") {
      chooseTaskPanel(false);
      return;
    }
    setPanelOpen(panel, false);
    if (panel === "background") setSubAgentFocus(null);
  };
  const refreshKey = `${state.turnTick}:${finishedToolCalls}`;
  const log = [...state.olderItems, ...state.items];
  const receipt = state.historyReceived && viewerFile ? saveReceipt(log, viewerFile) : null;
  const generated = state.turnInFlight ? liveDeck(state.items, viewerFile) : undefined;
  const viewerProps = { threadId, refreshKey: `${refreshKey}:${opened.opening}`, generated, draft: state.docDrafts[viewerFile ?? ""], at: placeIn(viewerFile ?? ""), receipt };
  const workflowSteps = threadWorkflow && threadRun ? workflowProgress(threadWorkflow, threadRun) : null;
  const refreshSignal = `${refreshKey}:${threadRun?.steps.length ?? 0}:${threadRun?.status ?? ""}`;
  const delivery = deliveryEvidence(log, state.workspaceRoot);
  const taskProps = { threadId, title: sessionLabel, task: threadTask, run: threadRun, workflowSteps, refreshSignal, delivery };
  const focusTaskId = subAgentFocus?.threadId === threadId ? subAgentFocus.taskId : null;
  const backgroundProps = { threadId, refreshKey: subAgentsTick, focusTaskId };
  const { poppedOut, popOut } = usePanelWindows({
    states: {
      task: { panel: "task", ...taskProps, busy: state.turnInFlight, canSaveAsWorkflow: !threadTask },
      browser: { panel: "browser", threadId },
      background: { panel: "background", ...backgroundProps },
      viewer: { panel: "viewer", path: viewerFile ?? null, ...viewerProps },
      plan: { panel: "plan", threadId, ...plans.panelState, busy: state.turnInFlight },
      files: { panel: "files", threadId, refreshKey: refreshSignal },
      side: { panel: "side", threadId },
    },
    titles: PANEL_TITLES,
    threadId,
    onAction: (action) => {
      if (action.type === "openTask") showScheduledTaskPage(action.task);
      else if (action.type === "saveAsWorkflow") startWorkflowDraft("");
      else if (action.type === "adopted" || action.type === "preview") opened.onPanelAction(action);
      else if (action.type === "view") viewFile(action.path);
      else if (action.type === "sendToChat") onBrowserPanelCapture(action.capture);
      else if (action.type === "sendComment") onSendComment(action.text, action.link);
      else if (action.type === "planComments" || action.type === "planSteps") plans.onPanelAction(action);
      else if (action.type === "stopAgent") onStop();
      else if (action.type === "tasksCleared") setSubAgentsTick((tick) => tick + 1);
      else onApprove(action.id, action.approved, action.scope);
    },
    onClosed: (panel, dock) => {
      if (!dock) closePanel(panel);
    },
  });
  const artifacts = artifactActions((id, path) => {
    setViewerFiles((files) => ({ ...files, [id]: path }));
    setPanelOpen("viewer", true, id);
  }, artifactStart.start, (id) => showSettings("design-systems", id ?? "new"));
  const viewFile = (path: string, at?: FilePlace) => {
    if (!isViewable(path)) return false;
    if (viewerFile === path) opened.reopen();
    setViewerFiles((files) => ({ ...files, [threadIdRef.current]: path }));
    setViewerAt(at && { file: `${threadIdRef.current}:${path}`, at: { ...at, asked: Date.now() } });
    setPanelOpen("viewer", true);
    if (poppedOut.includes("viewer")) focusPanelWindow("viewer");
    return true;
  };
  const { notices, overlay: noticeOverlay } = useChatNotices({ threadId, refreshKey, items: log, turnInFlight: state.turnInFlight }, draftCards, state.saveOffer, {
    saveDraft: (entry) => saveWorkflowDraft(entry),
    reviewDraft: reviewWorkflowDraft,
    saveAsWorkflow: startWorkflowDraft,
    saveAsSkill: (name) => onSend({ displayText: `/create-skill ${name}`, outgoingText: `/create-skill ${name}`, isInstant: false }),
    dismissOffer: () => dispatch({ type: "local_save_offer_dismissed" }),
    viewFile,
  });

  const composer = (
    <Composer
      turnInFlight={state.turnInFlight} compaction={state.compaction} turnStartedAt={state.turnStartedAt}
      suggestion={state.suggestion}
      onSuggestionDismiss={() => dispatch({ type: "local_suggestion_dismissed" })}
      totalTokens={state.totalTokens}
      workflowTest={state.workflowTest}
      commands={commands}
      onCommandsWanted={refreshCommands}
      modePill={
        onHome ? null : (
          <ModePill key={threadId}
            planMode={state.planMode}
            acceptEdits={state.acceptEdits}
            autoMode={state.autoMode}
            bypassMode={state.bypassMode}
            bypassAllowed={state.bypassAllowed}
            onOpenBypassSettings={() => showSettings("general", "bypass")}
            sendRaw={sendRaw}
          />
        )
      }
      environmentPicker={<EnvironmentPicker key={threadId}
          current={state.environment} update={state.workspaceUpdate} folder={state.workspaceRoot} disabled={state.turnInFlight} onPick={onSetEnvironment} />}
      modelPicker={<ModelPicker currentModel={state.model} onSwitch={onSwitchModel} />}
      effortPicker={<EffortPicker effort={state.effort} runsAs={state.effortRunsAs} levels={state.effortLevels} onChange={onSetEffort} />}
      usageRing={
        conversationView === "simple" ? null : (
          <ContextRing key={JSON.stringify([memory.scope, state.model])} onMemoryFile={memory.canOpen && !state.workspaceUpdate ? memory.openReference : undefined}
            threadId={threadId}
            totalTokens={state.totalTokens}
            contextWindow={state.contextWindow} turnInFlight={state.turnInFlight}
            cacheStats={state.cacheStats} estimated={state.usageEstimated}
          />
        )
      }
      onSend={onSend} card={doctor.card}
      onSteer={(note) => state.historyReceived && socketRef.current?.canSend() ? onSteer(note) : false}
      onStop={onStop} stopping={stopping}
      onLocalError={onLocalError}
      externalImage={pendingBrowserCapture}
      onExternalImageConsumed={() => setPendingBrowserCapture(null)}
      externalPptxCapture={pendingPptxCapture}
      onExternalPptxCaptureConsumed={() => setPendingPptxCapture(null)}
      artifact={artifactStart.kind}
      onArtifactRemoved={artifactStart.clear}
      designSystem={artifactStart.designSystem} onDesignSystem={artifactStart.chooseDesignSystem}
      onManageDesignSystems={(startNew) => showSettings("design-systems", startNew ? "new" : null)}
      externalDraft={pendingComposerDraft}
      onExternalTextConsumed={() => setPendingComposerDraft(null)} onHasDraftChange={setComposerHasDraft}
    />
  );

  const panelOpen = (panel: PanelId) =>
    panel === "task" ? taskPanelShown : panel === "viewer" ? Boolean(viewerFile) : (panel !== "memory" || memory.canOpen) && openPanels.includes(panel);
  const visiblePanels = PANEL_IDS.filter((panel) => panelOpen(panel) && !poppedOut.includes(panel));
  const renderPanel = (panel: PanelId) => {
    if (panel === "task") {
      return (
        <TaskPanel
          {...taskProps}
          onOpenTask={showScheduledTaskPage}
          onSaveAsWorkflow={threadTask ? undefined : () => startWorkflowDraft("")}
          busy={state.turnInFlight}
          onView={viewFile}
          onOpenPlan={() => setPanelOpen("plan", true)}
        />
      );
    }
    if (panel === "viewer" && viewerFile) {
      return <ViewerAdopted.Provider value={opened.adopt}>
        <ViewerPanel key={`${threadId}:${viewerFile}`} path={viewerFile} {...viewerProps} busy={state.turnInFlight} items={state.items} onSendComment={onSendComment} onFileChanged={(changed) => (changed ? viewFile(changed) : closePanel("viewer"))} />
      </ViewerAdopted.Provider>;
    }
    if (panel === "browser") {
      return <BrowserPanel threadId={threadId} onSendToChat={onBrowserPanelCapture} onStopAgent={onStop} />;
    }
    if (panel === "files") return <ViewerAdopted.Provider value={opened.renewPreview}>
      <FilesPanel threadId={threadId} refreshKey={refreshSignal} onView={viewFile} onPreview={opened.preview} />
    </ViewerAdopted.Provider>;
    if (panel === "memory" && state.workspaceRoot) return <WorkspaceMemoryPanel key={memory.scope} threadId={threadId} workspaceName={memory.name} folder={state.workspaceRoot} scope={memory.scope} closeRef={memory.closeRef} initialFile={memory.dialog?.file} initialRevision={memory.dialog?.revision} referenceKey={memory.key} onReferenceHandled={memory.clearReference} canDraft={!composerHasDraft} onDraft={text => setPendingComposerDraft({ text })} onClose={closeMemory} />;
    if (panel === "side") return <SideChatPanel key={threadId} threadId={threadId} />;
    if (panel === "plan") return <PlanPanel {...plans.panelProps} busy={state.turnInFlight} />;
    return <BackgroundTasksPanel key={threadId} {...backgroundProps} onApprove={onApprove} onCleared={() => setSubAgentsTick((tick) => tick + 1)} />;
  };

  // The page's title: the conversation's name, or where in Scheduled this is.
  const pageTitle =
    artifactsOpen || pageView === "sessions" ? (
      <div className="min-w-0 flex-1" />
    ) : navMode === "create" && isScheduledTaskThread ? (
      <RunBreadcrumb
        task={threadTask}
        threadId={threadId}
        statusLabel={threadWorkflow && threadRun ? workflowRunLabel(threadWorkflow, threadRun) : null}
        onOpenPortal={() => showScheduledTaskPage(null)}
        onOpenTask={showScheduledTaskPage}
      />
    ) : navMode === "create" && !onHome ? (
      <ThreadHeader sessionLabel={sessionLabel} />
    ) : selectedTask && !workflowDraft ? (
      <TaskPageBreadcrumb task={selectedTask} onOpenPortal={() => showScheduledTaskPage(null)} />
    ) : (
      <div className="min-w-0 flex-1" />
    );

  const togglePanelOrWindow = (panel: Exclude<PanelId, "task">) => {
    if (panel === "memory" && panelOpen(panel)) closePanel(panel);
    else if (poppedOut.includes(panel)) focusPanelWindow(panel);
    else togglePanel(panel);
  };
  const panelToggles = (
    <PanelToggles
      open={(panel) => panelOpen(panel) || poppedOut.includes(panel)}
      onToggle={(panel) => (panel === "task" ? toggleTaskPanel() : togglePanelOrWindow(panel))}
      inConversation={inConversation} inWorkspace={memory.canOpen}
      onStartScreen={navMode === "create" && onHome && !artifactsOpen && pageView !== "sessions"}
      pinned={pinnedItems}
      onPinnedChange={setPinnedItems}
      sidebar={{ open: navPinned, toggle: () => setNavPinned(!navPinned) }}
      artifactsOpen={artifactsOpen}
      backgroundTitle={subAgents.title}
      running={subAgents.running}
      waiting={subAgents.waiting}
    />
  );

  return (
    <ThreadIdContext.Provider value={threadId}><WorkspaceRuleScope value={{ threadId, environment: state.environment, folder: state.workspaceRoot, ready: memory.canOpen && !state.workspaceUpdate }}>
    <div className="relative flex h-full flex-col">
      {DRAWS_TITLE_BAR && <TitleBar navPinned={navPinned} title={pageTitle} toggles={panelToggles} onSettings={() => setSettingsOpen(true)} />}
      <div className="relative flex min-h-0 flex-1">
        <PanelDock
          visible={inConversation ? visiblePanels : visiblePanels.filter(panel => panel === "memory")}
          titles={PANEL_TITLES}
          render={renderPanel}
          onClose={closePanel}
          onPopOut={canOpenPanelWindows() ? popOut : undefined}
          leftInset={navPinned ? NAV_RAIL_EXPANDED_WIDTH : 0}
          chat={
            <div className="relative flex h-full min-w-0 flex-1 flex-col">
              {inConversation && findKey !== null && <FindInPage partial={!!state.pageCursor} focusKey={findKey} onClose={() => setFindKey(null)} />}
              {!DRAWS_TITLE_BAR && (
                <PageHeader navPinned={navPinned} title={pageTitle} toggles={panelToggles} onSettings={() => setSettingsOpen(true)} onShortcuts={() => setShortcutsOpen(true)} />
              )}
              <ConversationConnection key={threadId} ready={state.historyReceived} status={connectionStatus} attempt={connectionAttempt} onRetry={() => setConnectionAttempt((attempt) => attempt + 1)} />
              {threadsUnavailable && (
                <div role="status" className="flex items-center justify-center gap-3 bg-[var(--panel-bg)] px-4 py-2 text-sm text-[var(--muted)]">
                  {navCopy("noList")}
                  <button type="button" className="underline underline-offset-2" onClick={refreshThreads}>{navCopy("reload")}</button>
                </div>
              )}
              {pageView === "sessions" ? (
                <SessionsPage threads={threadsUnavailable ? [] : threads} workspaceId={current ? (state.historyReceived ? threadEnvironment : current.environment) : null} />
              ) : artifactsOpen ? (
                <ArtifactsPage onOpen={artifacts.open} onMake={artifacts.make} />
              ) : navMode === "create" && threadWorkflow && threadTask && threadRun ? (
                <WorkflowRunView
                  task={threadTask}
                  run={threadRun}
                  workflow={threadWorkflow}
                  onRetry={(stepId) => retryWorkflow(threadTask, threadRun, stepId)}
                  onAnswer={(...answer) => answerWorkflow(threadTask, threadRun, ...answer)}
                  onEditStep={(stepId) => editWorkflowStep(threadTask, stepId)}
                  onStop={() => stopWorkflow(threadTask, threadRun)}
                  onInvestigate={(model) => investigateWorkflow(threadTask, threadRun, model)}
                />
              ) : navMode === "create" && handingOff ? (
                <InvestigationHandoff error={state.error} />
              ) : navMode === "create" && onHome ? (
                // A new conversation: greeting and message box centered in the page.
                <div className="flex min-h-0 flex-1 flex-col items-center justify-center pb-[6vh]">
                  <HomeGreeting />
                  {state.error && (
                    <div className="mx-auto w-full max-w-[880px] px-4 py-1 text-sm text-red-500">{state.error}</div>
                  )}
                  {composer}
                </div>
              ) : navMode === "create" ? (
                <SteerActionsContext.Provider value={{ ...steers.actions, composerHasDraft }}><QuestionActionsContext.Provider value={cardActions}><ViewFile.Provider value={viewFile}><OpenDesignSystem.Provider value={(id) => showSettings("design-systems", id)}><OpenConnector.Provider value={(name) => showSettings("connectors", name)}><DetachScript.Provider value={onDetachScript}><BackgroundTasks.Provider value={{ statuses: subAgents.statuses, runs: subAgents.runs, open: (taskId) => { setSubAgentFocus({ threadId, taskId }); setPanelOpen("background", true); } }}>
                  <ChatLog
                    items={state.items}
                    turnInFlight={state.turnInFlight}
                    connectorTools={state.connectorTools}
                    onApprove={onApprove}
                    onAnswerPlan={plans.answer}
                    onOpenPlan={() => setPanelOpen("plan", true)}
                    onEditMessage={state.turnInFlight ? undefined : onEditMessage}
                    onRewindMessage={state.turnInFlight ? undefined : onRewindMessage}
                    onReviewTaskDraft={onReviewTaskDraft}
                    onDismissTaskDraft={onDismissTaskDraft}
                    onReviewWorkflowDraft={reviewWorkflowDraft}
                    draftCards={draftCards}
                    folderActions={{
                      folders: state.folders,
                      busy: state.turnInFlight,
                      onAddFolder: (folder) => socketRef.current?.send({ type: "add_folder", folder }),
                      onTryAgain: () => sendRaw("I added the folder. Please try again."),
                      ...cardAnswers(dispatch, (message) => socketRef.current?.send(message)),
                      onOpenFolderSettings: () => showSettings("workspace", null),
                    }}
                    onPptxShapePicked={onPptxShapePicked}
                    olderItems={state.olderItems}
                    olderStatus={state.pageCursor && state.turnInFlight ? "none" : state.olderStatus}
                    onLoadOlder={onLoadOlderMessages} loading={!state.historyReceived}
                  />
                  {/* Aligned with the chat column (ChatLog's wrapper and Composer's root), not the window. */}
                  {state.error && (
                    <div className="mx-auto w-full max-w-[880px] px-4 py-1 text-sm text-red-500">{state.error}</div>
                  )}
                  <NoticeStack notices={[...docDraftNotices(state.docDrafts, viewFile), ...notices]} />{noticeOverlay}
                  {composer}
                </BackgroundTasks.Provider></DetachScript.Provider></OpenConnector.Provider></OpenDesignSystem.Provider></ViewFile.Provider></QuestionActionsContext.Provider></SteerActionsContext.Provider>
              ) : workflowDraft ? (
                <WorkflowDraftPage
                  threadId={workflowDraft.threadId}
                  threadTitle={workflowDraft.threadTitle}
                  nameHint={workflowDraft.nameHint}
                  initial={workflowDraft.initial}
                  revision={workflowDraft.revision}
                  onSaveRevision={saveWorkflowRevision}
                  onBack={leaveWorkflowDraft}
                  onDiscard={leaveWorkflowDraft}
                  onSave={(name, workflow) =>
                    setScheduledTaskModal({
                      task: null,
                      newWorkflow: workflow,
                      initialName: name,
                      initialEnvironment: workflowDraft.environment,
                      fromDraft: workflowDraft.draftId,
                      fromThread: workflowDraft.threadId,
                    })
                  }
                />
              ) : (
                <RunPanel
                  tasks={scheduledTasks} workspaceId={threadRun?.workspace_id ?? (current ? threadEnvironment : null)}
                  onScheduledTasksChanged={refreshScheduledTasks}
                  selectedTask={selectedTask}
                  onSelectTask={showScheduledTaskPage}
                  onOpenTask={openScheduledTask}
                  onEditTask={(task) => setScheduledTaskModal({ task })}
                  onRunNow={runTaskNow}
                  focusStepId={focusStepId}
                  onCreateWithCoscribe={createTaskWithCoscribe}
                  onBuildWorkflow={() => setScheduledTaskModal({ task: null, newWorkflow: EMPTY_WORKFLOW })}
                />
              )}
              {scheduledTaskModal && (
                <ScheduledTaskModal
                  task={scheduledTaskModal.task}
                  draft={scheduledTaskModal.draft?.draft}
                  newWorkflow={scheduledTaskModal.newWorkflow}
                  initialName={scheduledTaskModal.initialName}
                  initialEnvironment={scheduledTaskModal.initialEnvironment}
                  fromDraft={scheduledTaskModal.fromDraft}
                  fromThread={scheduledTaskModal.fromThread}
                  onClose={() => setScheduledTaskModal(null)}
                  onSaved={onTaskSaved}
                />
              )}
              <SettingsModal
                open={settingsOpen}
                initialCategory={settingsCategory}
                start={settingsStart}
                onDescribeDesignSystem={() => artifacts.make("design-system", true)}
                onCreateSkill={onCreateSkill}
                onClose={() => { setSettingsOpen(false); setSettingsCategory(undefined); setSettingsStart(null); }}
              />
              {shortcutsOpen && <ShortcutsDialog onClose={() => setShortcutsOpen(false)} />}
            </div>
          }
        />
      </div>
      {/* Last in the page: the desktop shell works out which parts of the
       * window drag it in page order, so the sidebar's own buttons must
       * come after every drag area they sit on. */}
      <NavRail
        threadId={threadId}
        pinned={navPinned}
        onPinnedChange={setNavPinned}
        showToggle
        threads={threadsUnavailable ? [] : threads}
        onThreadsChanged={refreshThreads}
        onThreadRenamed={renameThreadLocally}
        mode={showingScheduled ? "run" : "create"}
        onModeChange={onNavModeChange}
        artifactsOpen={artifactsOpen}
        scheduledTasks={scheduledTasks}
        onScheduledTasksChanged={refreshScheduledTasks}
        activeTaskId={navMode === "run" ? selectedTaskId : (threadTask?.trigger_id ?? null)}
        onOpenScheduledTask={openScheduledTask}
        onEditScheduledTask={(task) => setScheduledTaskModal({ task })}
        onRunScheduledTaskNow={(task) => void runTaskNow(task).then((failed) => failed && onLocalError(failed))}
        onNewScheduledTask={createTaskWithCoscribe}
      />
    </div>
    </WorkspaceRuleScope></ThreadIdContext.Provider>
  );
}

export default App;
