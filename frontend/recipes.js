import { api } from "./api.js";
import { $, element } from "./dom.js";
import { criteria, emptyFilters, findRecipes, MACROS } from "./filters.js";
import { addNamedIngredient } from "./ingredients.js";
import { closeRecipeForm, openRecipeForm } from "./recipe-form.js";
import { currentRoute, go } from "./route.js";
import { refreshUsage } from "./usage.js";

const form = $("recipe-filters");
const VIEW_KEY = "recipe-view";
const LEVELS = ["Easy", "Medium", "Hard"];
const FRACTIONS = [[1 / 8, "⅛"], [1 / 4, "¼"], [1 / 3, "⅓"], [1 / 2, "½"], [2 / 3, "⅔"], [3 / 4, "¾"]];
// Units written as words, which need a plural: "2 cups" but "2 lb".
const WORD_UNITS = /^(cup|pint|quart|gallon|clove|rib|stalk|can|jar|slice|piece|sprig|package|stick|head)$/;

let recipes = null;
let groups = [];
let pantryEmpty = false;
let openId = null; // The recipe on screen.
let filters = emptyFilters();
let editing = null; // The id of the recipe being edited.
let latestLoad = 0;
let listScroll = 0;

/* ---------- Formatting ---------- */

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
const formatDate = (iso) => dateFormat.format(new Date(`${iso}T00:00`));

function formatMinutes(minutes) {
  if (minutes === null || minutes === undefined) return "–";
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return [hours && `${hours} hr`, (rest || !hours) && `${rest} min`].filter(Boolean).join(" ");
}

function formatQuantity(quantity) {
  const whole = Math.floor(quantity);
  const fraction = FRACTIONS.find(([value]) => Math.abs(quantity - whole - value) < 0.01);
  return fraction ? `${whole || ""}${fraction[1]}` : String(Math.round(quantity * 100) / 100);
}

function formatAmount({ quantity, unit }) {
  if (quantity === null) return unit;
  const plural = quantity > 1 && WORD_UNITS.test(unit) ? "s" : "";
  return `${formatQuantity(quantity)} ${unit}${plural}`.trim();
}

function levelBadge(level) {
  const badge = element("span", { className: "level", textContent: level || "Not rated" });
  badge.dataset.level = level;
  return badge;
}

const imageAddress = (path) => `${window.RECIPE_BOX_API}/api${path}`;

function pictureOf(recipe, className) {
  return recipe.image
    ? element("img", { className, src: imageAddress(recipe.image), alt: "", loading: "lazy" })
    : element("div", { className: `${className} no-picture`, textContent: "No picture" });
}

/* ---------- List ---------- */

const SHOWN_MISSING = 3;

/** One quiet line: what to shop for, or that there's nothing to buy. */
function needLine({ missing }) {
  if (!missing) return "";
  if (!missing.length) return element("p", { className: "need ready", textContent: "✓ You have the key ingredients" });
  const names = missing.slice(0, SHOWN_MISSING).map(({ name, expired }) => (expired ? `${name} (expired)` : name));
  const more = missing.length - names.length;
  return element(
    "p",
    { className: "need" },
    element("strong", { textContent: "Need: " }),
    names.join(", ") + (more ? ` +${more} more` : ""),
  );
}

const missList = (misses) =>
  element("ul", { className: "misses" }, ...misses.map((textContent) => element("li", { textContent })));

function card({ recipe, misses }) {
  const { macros } = recipe;
  const link = element(
    "a",
    { className: "recipe-card", href: `#recipes/${recipe.id}` },
    pictureOf(recipe, "thumb"),
    element("h3", { textContent: recipe.name }),
    element("p", {}, levelBadge(recipe.difficulty), recipe.total_minutes === null ? "" : ` ${formatMinutes(recipe.total_minutes)}`),
    element("p", { textContent: `${Math.round(macros.calories)} kcal, ${macros.protein_g} g protein` }),
    recipe.categories.length ? element("p", { className: "hint", textContent: recipe.categories.join(", ") }) : "",
    needLine(recipe),
  );
  if (misses.length) link.append(missList(misses));
  return element("li", {}, link);
}

function tableRow({ recipe, misses }) {
  const cell = (label, content) => {
    const node = element("td", {}, content);
    node.dataset.label = label;
    return node;
  };
  const name = element(
    "th",
    { scope: "row" },
    element("a", { href: `#recipes/${recipe.id}`, textContent: recipe.name }),
    element("small", { textContent: recipe.categories.join(", ") }),
    needLine(recipe),
  );
  if (misses.length) name.append(missList(misses));
  return element(
    "tr",
    {},
    name,
    cell("Difficulty", levelBadge(recipe.difficulty)),
    cell("Time", formatMinutes(recipe.total_minutes)),
    ...MACROS.map(({ name: key, label, unit }) => cell(`${label} (${unit})`, String(recipe.macros[key]))),
  );
}

function table(items) {
  const heads = ["Recipe", "Difficulty", "Time", ...MACROS.map(({ label, unit }) => `${label} (${unit})`)];
  return element(
    "table",
    { className: "recipe-table" },
    element("thead", {}, element("tr", {}, ...heads.map((textContent) => element("th", { scope: "col", textContent })))),
    element("tbody", {}, ...items.map(tableRow)),
  );
}

const plural = (count) => `${count} ${count === 1 ? "recipe" : "recipes"}`;

function render() {
  $("recipe-tools").hidden = !recipes.length;
  const { labels } = criteria(filters, groups);
  const { matches, closest } = findRecipes(recipes, filters, groups);
  const items = matches.length ? matches.map((recipe) => ({ recipe, misses: [] })) : closest;

  $("recipe-count").textContent = !recipes.length
    ? "No recipes yet. Add your first one in Recipe Upload."
    : matches.length
      ? labels.length ? `${matches.length} of ${plural(recipes.length)}` : plural(recipes.length)
      : closest.length
        ? "No recipe matches everything. These come closest:"
        : "No recipes match these filters.";
  const results = items.length
    ? form.elements.view.value === "table"
      ? table(items)
      : element("ul", { className: "cards" }, ...items.map(card))
    : "";
  $("recipe-results").replaceChildren(results);
  $("pantry-hint").hidden = !pantryEmpty || !recipes.length;

  $("active-filters").replaceChildren(
    ...labels.map(({ label, clear }) => {
      const button = element("button", { type: "button", className: "active-filter", textContent: `${label} ✕` });
      button.setAttribute("aria-label", `Remove filter: ${label}`);
      button.addEventListener("click", () => {
        setFilters(clear(filters));
        ($("active-filters").querySelector("button") ?? form.elements.search).focus();
      });
      return button;
    }),
  );
  if (labels.length) {
    const all = element("button", { type: "button", className: "active-filter clear", textContent: "Clear all" });
    all.addEventListener("click", () => {
      $("suggest-form").reset();
      $("suggest-note").textContent = "";
      setFilters({ ...emptyFilters(), sort: filters.sort });
      form.elements.search.focus();
    });
    $("active-filters").append(all);
  }
}

/* ---------- Filters ---------- */

function filterChips(title, name, values) {
  const chips = values.map((value) => {
    const count = recipes.filter((r) => r.difficulty === value || r.categories.includes(value)).length;
    return element(
      "label",
      { className: "chip" },
      element("input", { type: "checkbox", name, value }),
      element("span", { textContent: count ? `${value} (${count})` : value }),
    );
  });
  const group = element(
    "fieldset",
    {},
    element("legend", { textContent: title }),
    element("div", { className: "chips" }, ...chips),
  );
  group.hidden = !values.length;
  return group;
}

const checkedValues = (name) =>
  [...form.querySelectorAll(`[name="${name}"]:checked`)].map((box) => box.value);

function numberFrom(input) {
  return input.value !== "" && input.valueAsNumber >= 0 ? input.valueAsNumber : null;
}

function readFilters() {
  filters = {
    ...emptyFilters(),
    search: form.elements.search.value,
    sort: form.elements.sort.value,
    categories: checkedValues("category"),
    difficulties: checkedValues("difficulty"),
    max_minutes: numberFrom(form.elements.max_minutes),
  };
  for (const { name } of MACROS) {
    for (const side of ["min", "max"]) {
      const value = numberFrom(form.elements[`${side}-${name}`]);
      if (value !== null) filters[side][name] = value;
    }
  }
}

/** Show `filters` in the form, so they can be seen and changed by hand. */
function fillFilters() {
  form.elements.search.value = filters.search;
  form.elements.sort.value = filters.sort;
  form.elements.max_minutes.value = filters.max_minutes ?? "";
  for (const box of form.querySelectorAll('[name="category"]')) box.checked = filters.categories.includes(box.value);
  for (const box of form.querySelectorAll('[name="difficulty"]')) box.checked = filters.difficulties.includes(box.value);
  for (const { name } of MACROS) {
    for (const side of ["min", "max"]) form.elements[`${side}-${name}`].value = filters[side][name] ?? "";
  }
}

function setFilters(next) {
  filters = next;
  fillFilters();
  render();
}

function buildNumberFilters() {
  const input = (name, label) =>
    element("input", { type: "number", name, min: "0", step: "any", inputMode: "decimal", placeholder: label });
  $("filter-numbers").append(
    element("label", { className: "field" }, "Total time (min)", input("max_minutes", "Max")),
    ...MACROS.map(({ name, label, unit }) => {
      const [min, max] = ["min", "max"].map((side) => {
        const node = input(`${side}-${name}`, side === "min" ? "Min" : "Max");
        node.setAttribute("aria-label", `${side === "min" ? "Minimum" : "Maximum"} ${label.toLowerCase()} (${unit})`);
        return node;
      });
      return element("fieldset", { className: "field range" }, element("legend", { textContent: `${label} (${unit})` }), min, max);
    }),
  );
  form.elements.max_minutes.setAttribute("aria-label", "Maximum total time in minutes");
}

async function suggest(event) {
  event.preventDefault();
  const button = $("suggest-button");
  if (button.disabled) return;
  const input = $("suggest-text");
  const text = input.value.trim();
  $("suggest-error").textContent = "";
  input.removeAttribute("aria-invalid");
  $("suggest-note").textContent = "Finding recipes…";
  button.disabled = true;
  try {
    const result = await api("/recipes/suggest", { method: "POST", body: { text } });
    setFilters(result.filters);
    $("suggest-note").textContent = `Filters set for “${text}”. ${result.note}`;
  } catch (error) {
    $("suggest-note").textContent = "";
    $("suggest-error").textContent = error.message;
    if (error.field === "text") {
      input.setAttribute("aria-invalid", "true");
      input.focus();
    }
  } finally {
    button.disabled = false;
    refreshUsage();
  }
}

/* ---------- One recipe ---------- */

function showOnly(id) {
  for (const name of ["recipe-browse", "recipe-view", "recipe-edit"]) $(name).hidden = name !== id;
}

function backLink() {
  const link = element("a", { href: "#recipes", className: "back", textContent: "← All recipes" });
  link.addEventListener("click", (event) => {
    event.preventDefault();
    go("recipes");
  });
  return link;
}

function macroTable({ macros, servings, estimated }) {
  const round = (value) => Math.round(value * 10) / 10;
  const rows = MACROS.map(({ name, label, unit }) =>
    element(
      "tr",
      {},
      element("th", { scope: "row", textContent: label }, estimated.includes(name) ? element("span", { className: "tag", textContent: " estimated" }) : ""),
      element("td", { textContent: `${macros[name]} ${unit}` }),
      element("td", { textContent: `${round(macros[name] * servings).toLocaleString()} ${unit}` }),
    ),
  );
  const heads = ["", "Per serving", "Whole recipe"].map((textContent) => element("th", { scope: "col", textContent }));
  return element(
    "table",
    { className: "macro-table" },
    element("thead", {}, element("tr", {}, ...heads)),
    element("tbody", {}, ...rows),
  );
}

const STATUS_TEXT = { missing: "Need", expired: "Expired", always: "Always have" };
const KIND_TEXT = { basic: "Not on your list", optional: "Optional" };

function smallButton(text, label, action) {
  const button = element("button", { type: "button", className: "small-button", textContent: text });
  button.setAttribute("aria-label", label);
  button.addEventListener("click", action);
  return button;
}

/** Whether the user has an ingredient. Selecting it offers quick ways to correct that. */
function pantryStatus({ kind, name, status }, problem) {
  if (status === "have") return [element("span", { className: "visually-hidden", textContent: "You have this" })];
  const setAlways = (method) => async ({ target }) => {
    target.disabled = true;
    try {
      await api("/ingredients/always", { method, body: { name } });
    } catch (error) {
      target.disabled = false;
      problem.textContent = error.message;
      problem.scrollIntoView({ block: "center" });
      return;
    }
    refreshOpenRecipe();
  };
  const text = (status === "missing" && KIND_TEXT[kind]) || STATUS_TEXT[status];
  const choices = element("div", { className: "stock-choices", hidden: true });
  if (status === "always") {
    choices.append(smallButton("Stop assuming this", `Stop assuming you always have ${name}`, setAlways("DELETE")));
  } else {
    choices.append(
      smallButton("Add to my ingredients", `Add ${name} to my ingredients`, () => addNamedIngredient(name)),
      smallButton("I always have this", `I always have ${name}`, setAlways("PUT")),
    );
  }
  const toggle = element("button", { type: "button", className: "stock", textContent: text });
  toggle.setAttribute("aria-label", `${text}: ${name}`);
  toggle.setAttribute("aria-expanded", "false");
  toggle.addEventListener("click", () => {
    choices.hidden = !choices.hidden;
    toggle.setAttribute("aria-expanded", String(!choices.hidden));
  });
  return [toggle, choices];
}

function pantrySummary(pantry) {
  if (!pantry) {
    const link = element("a", { href: "#ingredients", textContent: "Ingredients" });
    link.addEventListener("click", openIngredients);
    return element("p", { className: "hint" }, "Add what you have at home in ", link, " to see what this recipe still needs.");
  }
  if (!pantry.total) return "";
  const have = pantry.total - pantry.missing.length;
  return have === pantry.total
    ? element("p", { className: "need ready", textContent: "✓ You have the key ingredients" })
    : element("p", { className: "need", textContent: `You have ${have} of ${pantry.total} key ingredients. Amounts aren't checked.` });
}

function openIngredients(event) {
  event.preventDefault();
  go("ingredients");
}

function renderRecipe({ recipe, image, pantry, category_options: categoryOptions }) {
  const heading = element("h2", { tabIndex: -1, textContent: recipe.name });
  const edit = element("button", { type: "button", className: "primary", textContent: "Edit" });
  const remove = element("button", { type: "button", textContent: "Delete" });
  const problem = element("p", { className: "error" });
  problem.setAttribute("role", "alert");
  edit.addEventListener("click", () => startEdit({ recipe, image, categoryOptions }, problem));
  remove.addEventListener("click", () => deleteRecipe(recipe, remove, problem));

  const facts = [
    ["Difficulty", levelBadge(recipe.difficulty)],
    ["Servings", String(recipe.servings)],
    ["Prep", formatMinutes(recipe.prep_minutes)],
    ["Cook", formatMinutes(recipe.cook_minutes)],
    ["Total", formatMinutes(recipe.total_minutes)],
    ["Added", formatDate(recipe.added_on)],
  ].map(([label, value]) => element("div", {}, element("dt", { textContent: label }), element("dd", {}, value)));

  const ingredients = recipe.ingredients.map((item, i) => {
    const amount = formatAmount(item);
    const checked = pantry?.items[i];
    const row = element("span", {},
      amount ? element("strong", { textContent: `${amount} ` }) : "",
      item.name,
      item.note ? element("span", { className: "note", textContent: `, ${item.note}` }) : "",
    );
    if (!checked) return element("li", {}, row);
    const line = element("li", {}, row, ...pantryStatus(checked, problem));
    line.dataset.status = checked.status;
    line.dataset.kind = checked.kind;
    return line;
  });

  const parts = [
    element("div", { className: "view-head" }, backLink(), element("div", { className: "view-actions" }, edit, remove)),
    problem,
    recipe.source === "photo"
      ? element("p", { className: "hint", textContent: "Worked out by AI from a photo, so ingredients and amounts may differ from the original dish." })
      : "",
    image ? element("img", { className: "view-picture", src: imageAddress(image), alt: "" }) : "",
    heading,
    recipe.description ? element("p", { textContent: recipe.description }) : "",
    element("dl", { className: "facts" }, ...facts),
    recipe.categories.length
      ? element("ul", { className: "chips tags" }, ...recipe.categories.map((textContent) => element("li", { textContent })))
      : "",
    element("h3", { id: "view-ingredients", tabIndex: -1, textContent: "Ingredients" }),
    pantrySummary(pantry),
    element("ul", { className: pantry ? "view-list checked" : "view-list" }, ...ingredients),
    element("h3", { textContent: "Steps" }),
    element("ol", { className: "view-list" }, ...recipe.steps.map((textContent) => element("li", { textContent }))),
    element("h3", { textContent: "Nutrition" }),
    macroTable(recipe),
  ];
  if (recipe.notes) {
    parts.push(element("h3", { textContent: "Notes" }), element("p", { className: "view-notes", textContent: recipe.notes }));
  }
  if (recipe.source_url) {
    const link = element("a", { href: recipe.source_url, target: "_blank", rel: "noopener noreferrer", textContent: "Original recipe" });
    parts.push(element("p", {}, link));
  }
  $("recipe-view").replaceChildren(...parts);
  return heading;
}

/** Show the open recipe again after the user's ingredients changed, without moving the page. */
async function refreshOpenRecipe() {
  if ($("recipes").hidden || $("recipe-view").hidden || !openId) return;
  const load = ++latestLoad;
  let body;
  try {
    body = await api(`/recipes/${openId}`);
  } catch {
    return; // What's on screen is still right about everything else.
  }
  if (load !== latestLoad) return;
  const top = window.scrollY;
  renderRecipe(body);
  $("view-ingredients").focus({ preventScroll: true });
  window.scrollTo(0, top);
}

async function openRecipe(id) {
  openId = id;
  const load = ++latestLoad;
  if (!$("recipe-browse").hidden) listScroll = window.scrollY;
  showOnly("recipe-view");
  $("recipe-view").replaceChildren(backLink(), element("p", { className: "empty", textContent: "Loading…" }));
  window.scrollTo(0, 0);
  let body;
  try {
    body = await api(`/recipes/${id}`);
  } catch (error) {
    if (load === latestLoad) $("recipe-view").replaceChildren(backLink(), element("p", { textContent: error.message }));
    return;
  }
  if (load === latestLoad) renderRecipe(body).focus({ preventScroll: true });
}

function startEdit({ recipe, image, categoryOptions }, problem) {
  if ($("upload-fields").disabled) {
    problem.textContent = "Recipe Upload is still reading a recipe. Try again when it's done.";
    return;
  }
  if (!closeRecipeForm()) return; // A new recipe in Recipe Upload may still need saving.
  editing = recipe.id;
  showOnly("recipe-edit");
  window.scrollTo(0, 0);
  const leave = () => (editing = null);
  openRecipeForm({
    isNew: false,
    container: $("recipe-edit"),
    title: "Edit recipe",
    hint: "",
    recipe,
    pictureUrl: image && imageAddress(image),
    categoryOptions,
    save: (body) => api(`/recipes/${recipe.id}`, { method: "PUT", body }),
    onSaved() {
      leave();
      openRecipe(recipe.id);
    },
    onClose() {
      leave();
      showOnly("recipe-view");
    },
  });
}

async function deleteRecipe(recipe, button, problem) {
  if (!confirm(`Delete “${recipe.name}”? This can't be undone.`)) return;
  button.disabled = true;
  try {
    await api(`/recipes/${recipe.id}`, { method: "DELETE" });
  } catch (error) {
    button.disabled = false;
    problem.textContent = error.message;
    return;
  }
  // Replace the address, so Back doesn't lead to a recipe that's gone.
  history.replaceState(null, "", "#recipes");
  go("recipes");
}

/* ---------- Start-up ---------- */

async function showList() {
  const load = ++latestLoad;
  const returning = $("recipe-browse").hidden;
  showOnly("recipe-browse");
  try {
    const body = await api("/recipes");
    if (load !== latestLoad) return;
    recipes = body.recipes;
    groups = body.category_groups;
    pantryEmpty = body.pantry_empty;
  } catch (error) {
    if (load !== latestLoad) return;
    const retry = element("button", { type: "button", textContent: "Try again" });
    retry.addEventListener("click", showList);
    $("recipe-tools").hidden = true;
    $("recipe-count").textContent = error.message;
    $("recipe-results").replaceChildren(retry);
    return;
  }
  // One of the user's own categories disappears when no recipe has it any more.
  const known = groups.flatMap(({ categories }) => categories);
  filters.categories = filters.categories.filter((name) => known.includes(name));
  $("filter-choices").replaceChildren(
    filterChips("Difficulty", "difficulty", LEVELS),
    ...groups.map(({ name, categories }) => filterChips(name, "category", categories)),
  );
  setFilters(filters);
  if (returning) window.scrollTo(0, listScroll);
}

function showRoute() {
  const [tab, id] = currentRoute();
  if (tab !== "recipes") return;
  if (editing) {
    // An unfinished edit stays open until it's saved or cancelled.
    history.replaceState(null, "", `#recipes/${editing}`);
    return;
  }
  if (id) openRecipe(encodeURIComponent(id));
  else showList();
}

export function startRecipes() {
  buildNumberFilters();
  try {
    form.elements.view.value = localStorage.getItem(VIEW_KEY) === "table" ? "table" : "cards";
  } catch {
    // Storage can be blocked. The default view is fine.
  }
  form.addEventListener("input", ({ target }) => {
    if (target.name === "view") {
      try {
        localStorage.setItem(VIEW_KEY, target.value);
      } catch {
        // The choice still applies until the page is reloaded.
      }
    }
    readFilters();
    render();
  });
  form.addEventListener("submit", (event) => event.preventDefault());
  $("suggest-form").addEventListener("submit", suggest);
  $("pantry-link").addEventListener("click", openIngredients);
  document.addEventListener("ingredients-changed", refreshOpenRecipe);
  window.addEventListener("popstate", showRoute);
  showRoute();
}
