import { SCHEDULED_THREAD_PREFIX } from "../../lib/nav";
import { getFirstWorkspace, getMcpServers, getProviders, getThreads } from "../../lib/rest";

export type StepId = "model" | "folder" | "task" | "app";
export type DoneSteps = Partial<Record<StepId, boolean>>;

type Answer<T> = PromiseSettledResult<T> | undefined;

/** What the server's answers say is done; a failed or unasked answer leaves a step as it was.
 * `hasModel` is whether the open conversation has a model: a key from the process environment
 * gives it one without listing a provider. */
export function doneFrom(
  answers: {
    providers: Answer<Record<string, unknown>>;
    folder: Answer<{ needed: boolean }>;
    threads: Answer<{ thread_id: string; message_count: number }[]>;
    servers: Answer<Record<string, unknown>>;
  },
  hasModel: boolean,
): DoneSteps {
  const { providers, folder, threads, servers } = answers;
  const done: DoneSteps = {};
  if (hasModel) done.model = true;
  else if (providers?.status === "fulfilled") done.model = Object.keys(providers.value).length > 0;
  if (folder?.status === "fulfilled") done.folder = !folder.value.needed;
  if (threads?.status === "fulfilled")
    done.task = threads.value.some((t) => !t.thread_id.startsWith(SCHEDULED_THREAD_PREFIX) && t.message_count > 0);
  if (servers?.status === "fulfilled") done.app = Object.keys(servers.value).length > 0;
  return done;
}

const skip = Promise.resolve(undefined);

/** Asks the server which steps are done. A step already done is not asked again: listing the
 * threads reads every thread's checkpoint. */
export async function doneSteps(known: DoneSteps, hasModel: boolean): Promise<DoneSteps> {
  const [providers, folder, threads, servers] = await Promise.all([
    hasModel || known.model ? skip : settle(getProviders()),
    known.folder ? skip : settle(getFirstWorkspace()),
    known.task ? skip : settle(getThreads()),
    known.app ? skip : settle(getMcpServers()),
  ]);
  return doneFrom({ providers, folder, threads, servers }, hasModel);
}

async function settle<T>(promise: Promise<T>): Promise<PromiseSettledResult<T>> {
  return (await Promise.allSettled([promise]))[0];
}
