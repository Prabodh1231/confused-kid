// App-wide state: the server's /api/state, the syllabus draft under review, and UI preferences.
import { api } from "./api.js";

export const store = {
  state: null,            // /api/state
  draft: null,            // syllabus being reviewed before saving
  picks: {},              // syllabus id -> last unit picked
  showJudge: localStorage.getItem("ck.showJudge") === "1",
};

export async function refresh() {
  store.state = await api("/api/state");
  document.dispatchEvent(new CustomEvent("ck:state"));
  return store.state;
}

export function setShowJudge(on) {
  store.showJudge = on;
  localStorage.setItem("ck.showJudge", on ? "1" : "0");
}
