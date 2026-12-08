import { offlineFamilies } from "./offline-command-help.js?v=2";

export function mountOfflineGuide() {
  const el = (id) => document.getElementById(id);
  const family = el("offline-family");
  const choice = el("offline-command");
  const copy = el("offline-copy-status");
  const groups = new Map(offlineFamilies.map((group) => [group.id, group]));
  family.replaceChildren(...offlineFamilies.map((group) => new Option(group.title, group.id)));

  function selected() {
    return groups.get(family.value).commands.find((entry) => entry.name === choice.value);
  }

  function command() {
    el("offline-usage").textContent = selected().usage;
    copy.textContent = "";
  }

  function choose(name) {
    const group = groups.get(name) || offlineFamilies[0];
    family.value = group.id;
    choice.replaceChildren(...group.commands.map((entry) => new Option(entry.name, entry.name)));
    el("offline-prerequisite").textContent = group.prerequisite;
    el("offline-result").textContent = group.readback;
    command();
  }

  family.addEventListener("change", () => choose(family.value));
  choice.addEventListener("change", command);
  el("offline-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(selected().help);
      copy.textContent = "已复制帮助命令。";
    } catch {
      copy.textContent = selected().help;
    }
  });
  choose(offlineFamilies[0].id);
  return { choose };
}
