const find = (id) => document.getElementById(id);
const taskSelect = find("benchmark");
const variantSelect = find("variant");
const address = new URL(window.location.href);
const formatNumber = new Intl.NumberFormat("en-US");

function addOptions(select, records, preferred) {
  select.replaceChildren(...records.map((record) => new Option(record.label, record.id)));
  if (records.some((record) => record.id === preferred)) {
    select.value = preferred;
  }
}

function cell(tag, text) {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}

function trialLink(record, agent, repeat) {
  const link = cell("a", record.reward.toFixed(1));
  link.href = record.result;
  link.setAttribute("aria-label", agent + " reward " + link.textContent + ", repeat " + repeat + ". Open result JSON.");
  return link;
}

function setAddress(task, variant) {
  address.searchParams.set("task", task.id);
  address.searchParams.set("mutant", variant.id);
  address.hash = window.location.hash;
  window.history.replaceState(null, "", address);
}

function displayTask(task) {
  find("task-title").textContent = task.title;
  find("task-subsystem").textContent = task.subsystem;
  find("task-description").textContent = task.summary;
  find("task-example").textContent = task.example;
  find("package-link").href = task.package;
  find("mutation-record").href = task.mutationRecord;

  const rows = task.repeats.map((repeat) => {
    const row = document.createElement("tr");
    const label = cell("th", repeat.repeat);
    label.scope = "row";
    const nop = document.createElement("td");
    nop.append(trialLink(repeat.nop, "NOP", repeat.repeat));
    const oracle = document.createElement("td");
    oracle.append(trialLink(repeat.oracle, "Oracle", repeat.repeat));
    row.append(label, nop, oracle);
    return row;
  });
  find("trial-results").replaceChildren(...rows);

  find("regression-note").textContent = formatNumber.format(task.regressions) + " upstream tests passed in every trial.";
  find("gate-summary").textContent = task.gates.length + " quality gates passed";
  find("task-gates").replaceChildren(...task.gates.map((gate) => {
    const item = document.createElement("li");
    item.append(cell("code", gate.id), cell("span", gate.name));
    return item;
  }));

  const note = find("equivalent-note");
  note.hidden = task.equivalent === 0;
  note.textContent = task.equivalent === 1 ? "The mutation record includes one AST-equivalent control." : "";
}

function displayVariant(task, variant) {
  const oracle = find("oracle-cases");
  const variantMeter = find("variant-cases");
  oracle.max = variantMeter.max = task.featureCases;
  oracle.value = task.oraclePassed;
  variantMeter.value = variant.passed;
  find("oracle-score").textContent = task.oraclePassed + "/" + task.featureCases;
  find("variant-score").textContent = variant.passed + "/" + task.featureCases;
  find("variant-behavior").textContent = variant.behavior;
  find("variant-verdict").textContent = "The verifier caught this variant in " + variant.failed +
    (variant.failed === 1 ? " feature test." : " feature tests.");
  find("variant-log").href = variant.log;
  const proof = find("duration-proof");
  proof.hidden = !variant.observation;
  proof.textContent = variant.observation || "";
}

async function setupExplorer() {
  const status = find("explorer-status");
  status.hidden = false;
  status.textContent = "Loading recorded trials…";
  try {
    const response = await fetch("demo/evidence.json?v=2");
    if (!response.ok) throw new Error("Could not load evidence");
    const { tasks } = await response.json();
    if (!Array.isArray(tasks) || !tasks.length) throw new Error("Task evidence is empty");

    addOptions(taskSelect, tasks, address.searchParams.get("task"));
    const selectedTask = () => tasks.find((task) => task.id === taskSelect.value);
    const selectTask = (preferred) => {
      const task = selectedTask();
      displayTask(task);
      addOptions(variantSelect, task.variants, preferred);
      displayVariant(task, task.variants.find((variant) => variant.id === variantSelect.value));
    };
    selectTask(address.searchParams.get("mutant"));
    taskSelect.addEventListener("change", () => {
      selectTask();
      const task = selectedTask();
      setAddress(task, task.variants[0]);
    });
    variantSelect.addEventListener("change", () => {
      const task = selectedTask();
      const variant = task.variants.find((item) => item.id === variantSelect.value);
      displayVariant(task, variant);
      setAddress(task, variant);
    });

    find("explorer").hidden = false;
    find("score-summary").open = false;
    status.hidden = true;
    if (window.location.hash === "#mutation") {
      find("mutation").scrollIntoView();
    }
  } catch {
    status.textContent = "The explorer could not load. The score summary and validation report are available.";
  }
}

setupExplorer();
