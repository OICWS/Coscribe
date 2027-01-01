import { exportSkill } from "../../../lib/pluginRest";
import { saveBlob } from "../../../lib/slides";

export async function downloadSkill(identity: string, plugin: boolean, sourceId?: string) {
  const { blob, name } = await exportSkill(identity, plugin, sourceId);
  saveBlob(blob, name);
}
