import { startIngredients } from "./ingredients.js";
import { startRecipeForm } from "./recipe-form.js";
import { startRecipes } from "./recipes.js";
import { currentRoute, go } from "./route.js";
import { startUpload } from "./upload.js";
import { startUsage } from "./usage.js";

const tabs = [...document.querySelectorAll('[role="tab"]')];

function showTab(id) {
  const selected = tabs.find((tab) => tab.getAttribute("aria-controls") === id) || tabs[0];
  for (const tab of tabs) {
    const active = tab === selected;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
    document.getElementById(tab.getAttribute("aria-controls")).hidden = !active;
  }
}

const openTab = (tab) => go(tab.getAttribute("aria-controls"));

function showTabFromUrl() {
  showTab(currentRoute()[0]);
}

tabs.forEach((tab, i) => {
  tab.addEventListener("click", () => openTab(tab));
  tab.addEventListener("keydown", (event) => {
    const target = {
      ArrowRight: tabs[(i + 1) % tabs.length],
      ArrowLeft: tabs[(i - 1 + tabs.length) % tabs.length],
      Home: tabs[0],
      End: tabs[tabs.length - 1],
    }[event.key];
    if (!target) return;
    event.preventDefault();
    openTab(target);
    target.focus();
  });
});

window.addEventListener("popstate", showTabFromUrl);

async function checkApi() {
  const status = document.getElementById("api-status");
  try {
    const response = await fetch(`${window.RECIPE_BOX_API}/api/health`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    status.textContent = "Server connected";
    status.dataset.state = "ok";
  } catch {
    status.textContent = "Server not reachable";
    status.dataset.state = "error";
  }
}

showTabFromUrl();
checkApi();
startRecipeForm();
startUpload();
startRecipes();
startUsage();
startIngredients({ onViewExpired: () => openTab(tabs[0]) });
