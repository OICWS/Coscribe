import { useEffect, useState } from "react";
import { integer, Presets } from "./InteractiveControls";
import { list, numberSetting, object, word, words, type Settings } from "./interactiveData";

type Question = { prompt: string; options: string[]; answer: number; explanation: string; hint: string };

function readQuestions(input: unknown): Question[] {
  return list(input, 16).flatMap((value) => {
    const item = object(value);
    if (!item) return [];
    const prompt = word(item.prompt);
    const options = words(item.options, 8);
    const answer = item.answer;
    if (!prompt || !Array.isArray(item.options) || options.length !== item.options.length
      || options.length < 2 || typeof answer !== "number" || !Number.isInteger(answer)
      || answer < 0 || answer >= options.length) return [];
    return [{ prompt, options, answer, explanation: word(item.explanation), hint: word(item.hint) }];
  });
}

function QuizQuestion({ question, selected, onSelect }: {
  question: Question; selected?: number; onSelect: (answer: number) => void;
}) {
  return <>
    <div className="visual-options">{question.options.map((option, i) => (
      <button key={i} type="button" disabled={selected !== undefined}
        data-mark={selected === undefined ? undefined : i === question.answer ? "right" : i === selected ? "wrong" : undefined}
        onClick={() => onSelect(i)}>
        <span aria-hidden="true" className="visual-option-marker" />
        <span className="visual-option-text">{option}</span>
        {selected !== undefined && i === question.answer && <small>Correct</small>}
        {selected === i && i !== question.answer && <small>Incorrect</small>}
      </button>
    ))}</div>
    {selected === undefined && question.hint && <details><summary>Show hint</summary><p>{question.hint}</p></details>}
    {selected !== undefined && <p className="visual-note" role="status">{question.explanation
      || (selected === question.answer ? "Correct." : "The correct answer is marked above.")}</p>}
  </>;
}

function Quiz({ questions }: { questions: Question[] }) {
  const [mode, setMode] = useState<"quiz" | "flashcards">("quiz");
  const [index, setIndex] = useState(0);
  const [revealed, setRevealed] = useState(false);
  const [answers, setAnswers] = useState<Record<number, number>>({});
  const question = questions[index];
  const selected = answers[index];
  function go(next: number) {
    setIndex(next);
    setRevealed(false);
  }
  const score = questions.filter((entry, i) => answers[i] === entry.answer).length;
  return <div className="visual-stack">
    <Presets values={[{ value: "quiz", label: "Quiz" }, { value: "flashcards", label: "Flashcards" }]}
      segmented selected={mode} onSelect={(value) => { setMode(value); setRevealed(false); }} />
    <h4 className="visual-question">{question.prompt}</h4>
    {mode === "quiz" ? <QuizQuestion key={index} question={question} selected={selected}
      onSelect={(answer) => setAnswers((previous) => ({ ...previous, [index]: answer }))} />
      : <div className="visual-flashcard">
        <button type="button" aria-expanded={revealed} onClick={() => setRevealed(!revealed)}>
          {revealed ? "Hide answer" : "Show answer"}
        </button>
        {revealed && <div><strong>{question.options[question.answer]}</strong><p>{question.explanation}</p></div>}
      </div>}
    <div className="visual-quiz-footer">
      <div className="visual-quiz-position" role="group" aria-label="Question navigation">
        {questions.map((_, i) => <button key={i} type="button" aria-label={`Question ${i + 1}`}
          aria-current={index === i ? "step" : undefined}
          disabled={mode === "quiz" && i !== index && answers[i] === undefined}
          onClick={() => go(i)}>{i + 1}</button>)}
        {mode === "quiz" && Object.keys(answers).length === questions.length && <span>{score} correct</span>}
      </div>
      <div className="visual-actions">
        <button type="button" disabled={index === 0} onClick={() => go(index - 1)}>Back</button>
        <button type="button" className="visual-primary-action" disabled={index + 1 === questions.length || (mode === "quiz" && selected === undefined)}
          onClick={() => go(index + 1)}>Next</button>
      </div>
    </div>
  </div>;
}

type TimerState = { phase: "focus" | "rest"; deadline: number | null; remaining: number; completed: number };

function startTimer(minutes: number): TimerState {
  return { phase: "focus", deadline: null, remaining: minutes * 60_000, completed: 0 };
}

function readTimer(state: TimerState, now: number, focus: number, rest: number): TimerState {
  if (state.deadline === null) return state;
  if (now < state.deadline) return { ...state, remaining: state.deadline - now };
  const cycle = (focus + rest) * 60_000;
  const cycles = Math.floor((now - state.deadline) / cycle);
  const boundary = state.deadline + cycles * cycle;
  const firstPhase = state.phase === "focus" ? "rest" : "focus";
  const firstDeadline = boundary + (firstPhase === "focus" ? focus : rest) * 60_000;
  const phase = now < firstDeadline ? firstPhase : state.phase;
  const deadline = phase === firstPhase ? firstDeadline : boundary + cycle;
  const completed = state.completed + cycles
    + (state.phase === "focus" || phase === state.phase ? 1 : 0);
  return { phase, deadline, remaining: deadline - now, completed };
}

function Timer({ settings }: { settings: Settings }) {
  const initialFocus = Math.round(numberSetting(settings, "focus", 25, 1, 120));
  const initialRest = Math.round(numberSetting(settings, "rest", 5, 1, 60));
  const [preset, setPreset] = useState(`${initialFocus}/${initialRest}`);
  const [focus, rest] = preset.split("/").map(Number);
  const [state, setState] = useState(() => startTimer(initialFocus));
  const running = state.deadline !== null;
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setState((previous) => readTimer(previous, Date.now(), focus, rest)), 250);
    return () => window.clearInterval(timer);
  }, [running, focus, rest]);
  const seconds = Math.ceil(state.remaining / 1000);
  const display = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  function toggle() {
    const now = Date.now();
    setState((current) => current.deadline === null
      ? { ...current, deadline: now + current.remaining }
      : { ...readTimer(current, now, focus, rest), deadline: null });
  }
  return <div className="visual-stack">
    <Presets values={[...new Set([`${initialFocus}/${initialRest}`, "25/5", "50/10"])].map((value) => ({ value, label: value }))}
      segmented selected={preset} onSelect={(value) => { setPreset(value); setState(startTimer(Number(value.split("/")[0]))); }} />
    <div className="visual-clock">
      <span>{state.phase === "focus" ? "Focus block" : "Break"}</span>
      <strong role="timer" aria-label="Time remaining">{display}</strong>
      <progress aria-label="Time remaining in this block" max={(state.phase === "focus" ? focus : rest) * 60_000}
        value={state.remaining} />
      <div className="visual-actions">
        <button type="button" className="visual-primary-action" onClick={toggle}>{running ? "Pause" : "Start"}</button>
        <button type="button" onClick={() => setState(startTimer(focus))}>Reset</button>
      </div>
      <small>Focus blocks completed · {integer(state.completed)}</small>
    </div>
  </div>;
}

function StepList({ kind, settings }: { kind: "steps" | "checklist" | "timeline"; settings: Settings }) {
  const items = list(settings.items, 24).flatMap((item) => {
    const value = object(item);
    const label = word(value?.label);
    return label ? [{ label, detail: word(value?.detail), time: word(value?.time, 50), status: word(value?.status, 50) }] : [];
  });
  const [checked, setChecked] = useState<Record<number, boolean>>({});
  const [current, setCurrent] = useState<number | null>(null);
  const active = current === null ? null : items[current];
  if (!items.length) return null;
  return <div className="visual-stack">
    {active && current !== null ? (
      <div className="visual-stack">
        <p className="visual-note">Step {current + 1} of {items.length}</p>
        <h4 className="visual-question">{active.label}</h4>
        {active.detail && <p>{active.detail}</p>}
        <div className="visual-actions">
          <button type="button" disabled={current === 0} onClick={() => setCurrent(current - 1)}>Back</button>
          <button type="button" disabled={current + 1 === items.length} onClick={() => setCurrent(current + 1)}>Next</button>
          <button type="button" onClick={() => setCurrent(null)}>View all steps</button>
        </div>
      </div>
    ) : <>
      <ol className={`visual-steps${kind === "timeline" ? " visual-timeline" : ""}`}>{items.map((item, i) => (
        <li key={i}>
          {kind === "checklist" ? <label><input type="checkbox" checked={!!checked[i]}
            onChange={(event) => setChecked({ ...checked, [i]: event.currentTarget.checked })} />{item.label}</label>
            : <strong>{item.time && `${item.time} · `}{item.label}</strong>}
          {item.status && <span className="visual-step-status">{item.status}</span>}
          {item.detail && <p>{item.detail}</p>}
        </li>
      ))}</ol>
      {kind === "steps" && <div className="visual-actions">
        <button type="button" onClick={() => setCurrent(0)}>View step by step</button>
      </div>}
    </>}
  </div>;
}

export function LearningVisual({ kind, settings }: { kind: string; settings: Settings }) {
  switch (kind) {
    case "quiz": {
      const questions = readQuestions(settings.questions);
      return questions.length ? <Quiz questions={questions} /> : null;
    }
    case "timer": return <Timer settings={settings} />;
    case "steps":
    case "timeline":
    case "checklist": return <StepList kind={kind} settings={settings} />;
    default: return null;
  }
}
