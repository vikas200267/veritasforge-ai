const buttons = Array.from(document.querySelectorAll(".replay-buttons button"));
const observed = document.querySelector("#observed");
const verdict = document.querySelector("#verdict");
const seconds = new Intl.NumberFormat("en-US");

for (const button of buttons) {
  button.addEventListener("click", () => {
    for (const choice of buttons) {
      choice.setAttribute("aria-pressed", String(choice === button));
    }
    observed.textContent = seconds.format(Number(button.dataset.seconds)) + " s";
    verdict.textContent = button.dataset.verdict;
    verdict.dataset.state = button.dataset.state;
  });
}
