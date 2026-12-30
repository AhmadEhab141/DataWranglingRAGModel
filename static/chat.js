const conversation = document.querySelector("#conversation");
const welcome = document.querySelector("#welcome");
const form = document.querySelector("#ask");
const input = document.querySelector("#question");
const send = document.querySelector("#send");
const reset = document.querySelector("#reset");
const status = document.querySelector("#status");
let history = [];
let busy = false;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function message(label, text, className = "") {
  const card = element("article", undefined, "message " + className);
  card.append(element("div", label, "label"), element("p", text));
  conversation.append(card);
  return card;
}

function showResult(result) {
  const card = message("Assistant · " + result.source, result.answer);
  if (result.rows && result.rows.length > 1) {
    const wrap = element("div", undefined, "table-wrap");
    const table = element("table");
    const head = element("tr");
    result.columns.forEach(column => head.append(element("th", column.replaceAll("_", " "))));
    const thead = element("thead");
    thead.append(head);
    const body = element("tbody");
    result.rows.forEach(row => {
      const tr = element("tr");
      row.forEach(value => tr.append(element("td", value === null ? "No value" : String(value))));
      body.append(tr);
    });
    table.append(thead, body);
    wrap.append(table);
    card.append(wrap);
  }
  if (result.sql) {
    const details = element("details");
    const parameters = result.parameters && result.parameters.length
      ? "\n\nParameters: " + JSON.stringify(result.parameters) : "";
    details.append(element("summary", "View SQL"), element("pre", result.sql + parameters));
    card.append(details);
  }
}

async function ask(question) {
  question = question.trim();
  if (!question || busy) return;
  busy = true;
  send.disabled = reset.disabled = true;
  welcome.hidden = true;
  message("You", question, "user");
  const waiting = message("Assistant", "Checking the database…");
  input.value = "";
  try {
    const response = await fetch("/api/ask", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({question, history: history.slice(-4)})
    });
    const result = await response.json();
    waiting.remove();
    if (!response.ok) throw new Error(result.error || "Request failed.");
    showResult(result);
    history.push({question, answer: result.answer, plan: result.plan || {}, ids: result.ids || []});
    history = history.slice(-4);
  } catch (error) {
    waiting.remove();
    message("Error", error.message || "Could not reach the local server.", "error");
  } finally {
    busy = false;
    send.disabled = reset.disabled = false;
    input.focus();
    window.scrollTo(0, document.body.scrollHeight);
  }
}

form.addEventListener("submit", event => { event.preventDefault(); ask(input.value); });
input.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    ask(input.value);
  }
});
document.querySelectorAll(".examples button").forEach(button =>
  button.addEventListener("click", () => ask(button.textContent)));
reset.addEventListener("click", () => {
  history = [];
  conversation.querySelectorAll(".message").forEach(node => node.remove());
  welcome.hidden = false;
  input.focus();
});
fetch("/api/status").then(response => response.json()).then(info => {
  status.textContent = info.ready ? info.model + " ready" : "Ollama not ready";
  status.className = "status " + (info.ready ? "ready" : "offline");
}).catch(() => { status.textContent = "Ollama not ready"; status.className = "status offline"; });
