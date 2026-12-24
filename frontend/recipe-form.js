// The form for checking a new recipe or editing a saved one. There is only one, so it is
// moved to wherever it's needed and holds one recipe at a time.
import { api } from "./api.js";
import { $, element } from "./dom.js";
import { MACROS } from "./filters.js";

const review = $("review-form");
const field = review.elements;

const SIMPLE_FIELDS = [
  "name", "description", "servings", "prep_minutes", "cook_minutes", "total_minutes",
  "difficulty", "source_url", "notes",
];

let current = null; // What the form was opened with, or null when it's not in use.
let saving = false;
let original = ""; // The recipe as opened, to tell whether anything changed.
let picture = null; // A Blob the user or the AI chose.
let pictureChanged = false;
let estimated = new Set();
let automatic = new Set(); // Categories that follow the numbers until the user changes them.
let automaticTimer = null;
let latestAutomatic = 0;

export function clearErrors(form) {
  for (const node of form.querySelectorAll(".error")) node.textContent = "";
  for (const input of form.querySelectorAll("[aria-invalid]")) input.removeAttribute("aria-invalid");
}

export function showError(form, prefix, error) {
  const slot = error.field && $(`${prefix}-${error.field}`);
  (slot || $(`${prefix}-form`)).textContent = error.message;
  const input = error.field && form.elements[error.field];
  if (input instanceof HTMLElement) {
    input.setAttribute("aria-invalid", "true");
    input.focus();
  } else {
    (slot || $(`${prefix}-form`)).scrollIntoView({ block: "center" });
  }
}

function showPicture(url) {
  const image = $("review-picture");
  if (image.src.startsWith("blob:")) URL.revokeObjectURL(image.src);
  image.hidden = !url;
  if (url) image.src = url;
  else image.removeAttribute("src");
  $("remove-picture").hidden = !url;
  $("picture-label").textContent = url ? "Change picture" : "Add a picture";
}

function choosePicture(blob) {
  picture = blob;
  pictureChanged = true;
  showPicture(blob && URL.createObjectURL(blob));
}

function removeButton(row, label, list) {
  const button = element("button", { type: "button", className: "remove", textContent: "Remove" });
  button.setAttribute("aria-label", `Remove ${label}`);
  button.addEventListener("click", () => {
    const next = row.nextElementSibling || row.previousElementSibling;
    row.remove();
    (next?.querySelector("input, textarea") || list.nextElementSibling).focus();
  });
  return button;
}

function labelled(label, input) {
  return element("label", {}, element("span", { textContent: label }), input);
}

function addIngredient(item = {}) {
  const row = element("li", { className: "ingredient-row" });
  const input = (name, props) => {
    const node = element("input", { type: "text", autocomplete: "off", ...props, value: item[name] ?? "" });
    node.dataset.key = name;
    return node;
  };
  row.append(
    labelled("Amount", input("quantity", { type: "number", min: "0", step: "any", inputMode: "decimal" })),
    labelled("Unit", input("unit", { maxLength: 40 })),
    labelled("Ingredient", input("name", { maxLength: 200 })),
    labelled("Note", input("note", { maxLength: 300 })),
    removeButton(row, item.name || "ingredient", $("review-ingredients")),
  );
  $("review-ingredients").append(row);
  return row;
}

function addStep(text = "") {
  const row = element("li", { className: "step-row" });
  const box = element("textarea", { rows: 3, value: text, maxLength: 5000 });
  box.setAttribute("aria-label", "Step");
  row.append(box, removeButton(row, "step", $("review-steps")));
  $("review-steps").append(row);
  return row;
}

function updateTotals() {
  const servings = Number(field.servings.value);
  const parts = MACROS.map(({ name, label, unit }) => {
    const value = Number(field[name].value) * servings;
    return `${label} ${Math.round(value).toLocaleString()} ${unit}`;
  });
  $("macro-total").textContent = servings > 0
    ? `Whole recipe (${servings} ${servings === 1 ? "serving" : "servings"}): ${parts.join(", ")}`
    : "";
  for (const { name } of MACROS) $(`est-${name}`).hidden = !estimated.has(name);
  $("macro-hint").textContent = estimated.size
    ? "Numbers marked “estimated” were worked out by AI from the ingredients. The rest come from the recipe."
    : "";
}

/* Categories */

const categoryBoxes = () => [...$("category-groups").querySelectorAll("input")];

function addCategory(row, name, checked) {
  const box = element("input", { type: "checkbox", value: name, checked });
  box.addEventListener("change", () => automatic.delete(name));
  row.append(element("label", { className: "chip" }, box, element("span", { textContent: name })));
}

function showCategories({ groups, automatic: names }, chosen) {
  automatic = new Set(names);
  $("category-groups").replaceChildren(
    ...groups.map(({ name, categories }, i) => {
      const row = element("div", { className: "chips" });
      for (const category of categories) addCategory(row, category, chosen.includes(category));
      const group = element("fieldset", {}, element("legend", { textContent: name }), row);
      group.hidden = !categories.length;
      if (i === groups.length - 1) row.id = "own-categories";
      return group;
    }),
  );
}

function addOwnCategory() {
  const input = $("new-category");
  const name = input.value.trim().replace(/\s+/g, " ");
  if (!name) return;
  const existing = categoryBoxes().find((box) => box.value.toLowerCase() === name.toLowerCase());
  if (existing) {
    existing.checked = true;
    automatic.delete(existing.value);
  } else {
    addCategory($("own-categories"), name, true);
    $("own-categories").parentElement.hidden = false;
  }
  input.value = "";
  input.focus();
}

function numbersChanged() {
  clearTimeout(automaticTimer);
  automaticTimer = setTimeout(updateAutomatic, 300);
}

async function updateAutomatic() {
  clearTimeout(automaticTimer);
  automaticTimer = null;
  const request = ++latestAutomatic;
  const names = [...MACROS.map(({ name }) => name), "total_minutes"];
  const query = new URLSearchParams(names.map((name) => [name, field[name].value]));
  let fits;
  try {
    fits = await api(`/recipes/automatic-categories?${query}`);
  } catch {
    return; // Only a convenience: the user can still tick them by hand.
  }
  if (request !== latestAutomatic) return;
  for (const box of categoryBoxes()) {
    if (automatic.has(box.value)) box.checked = fits.includes(box.value);
  }
}

function showDuplicates(duplicates) {
  const box = $("duplicate-box");
  box.hidden = !duplicates.length;
  const choices = duplicates.map(({ id, name, added_on }) => ({
    value: String(id),
    text: `Replace “${name}”, added ${added_on}`,
  }));
  if (duplicates.length) choices.push({ value: "keep", text: "Keep both" });
  $("duplicate-choices").replaceChildren(
    ...choices.map(({ value, text }) =>
      element("label", {}, element("input", { type: "radio", name: "on_duplicate", value }), text),
    ),
  );
}

/* Opening and closing */

/**
 * Show a recipe in the form, inside `container`.
 * `picture` is a Blob for a new recipe, `pictureUrl` the address of a saved one.
 * `save(body)` sends it, then `onSaved(saved)` or `onClose()` runs once the form is gone.
 */
export function openRecipeForm(options) {
  const { container, recipe, title, hint, categoryOptions, duplicates = [] } = options;
  current = options;
  container.append(review);
  review.reset();
  clearErrors(review);
  estimated = new Set(recipe.estimated);
  $("review-title").textContent = title;
  $("review-hint").textContent = hint;
  $("save-recipe").textContent = options.isNew ? "Save recipe" : "Save changes";
  $("discard-recipe").textContent = options.isNew ? "Discard" : "Cancel";
  for (const name of SIMPLE_FIELDS) field[name].value = recipe[name] ?? "";
  for (const { name } of MACROS) field[name].value = recipe.macros[name];
  $("review-ingredients").replaceChildren();
  $("review-steps").replaceChildren();
  recipe.ingredients.forEach((item) => addIngredient(item));
  recipe.steps.forEach((step) => addStep(step));
  picture = options.picture ?? null;
  pictureChanged = Boolean(picture);
  showPicture(picture ? URL.createObjectURL(picture) : options.pictureUrl);
  clearTimeout(automaticTimer);
  automaticTimer = null;
  latestAutomatic++;
  showCategories(categoryOptions, recipe.categories);
  showDuplicates(duplicates);
  updateTotals();
  original = JSON.stringify(collect());
  review.hidden = false;
  $("review-title").focus();
}

const hasChanges = () =>
  current.isNew || pictureChanged || $("new-category").value.trim() !== "" || JSON.stringify(collect()) !== original;

function close() {
  const closed = current;
  current = null;
  clearTimeout(automaticTimer);
  automaticTimer = null;
  latestAutomatic++;
  picture = null;
  showPicture(null);
  review.hidden = true;
  return closed;
}

/** Free the form for another recipe. False if the user would rather keep what's in it. */
export function closeRecipeForm() {
  if (!current) return true;
  if (saving) return false;
  const question = current.isNew
    ? `Discard “${field.name.value}”? It hasn't been saved.`
    : `Discard your changes to “${current.recipe.name}”?`;
  if (hasChanges() && !confirm(question)) return false;
  close().onClose();
  return true;
}

function collect() {
  const recipe = { source: current.recipe.source, macros: {}, estimated: [...estimated] };
  for (const name of SIMPLE_FIELDS) recipe[name] = field[name].value;
  for (const { name } of MACROS) recipe.macros[name] = field[name].value;
  recipe.ingredients = [...$("review-ingredients").children]
    .map((row) =>
      Object.fromEntries([...row.querySelectorAll("input")].map((input) => [input.dataset.key, input.value])),
    )
    .filter((item) => Object.values(item).some((value) => value.trim()));
  recipe.categories = categoryBoxes().filter((box) => box.checked).map((box) => box.value);
  recipe.steps = [...$("review-steps").querySelectorAll("textarea")].map((box) => box.value);
  return recipe;
}

async function saveRecipe(event) {
  event.preventDefault();
  if (saving) return;
  clearErrors(review);
  const broken = [...review.querySelectorAll("input")].find((input) => input.validity.badInput);
  if (broken) {
    $("er-form").textContent = "One of the numbers can't be read. Check the highlighted box.";
    broken.setAttribute("aria-invalid", "true");
    broken.focus();
    return;
  }
  const button = $("save-recipe");
  saving = button.disabled = true;
  addOwnCategory(); // In case one was typed but not added.
  if (automaticTimer) await updateAutomatic();
  const body = new FormData();
  body.set("recipe", JSON.stringify(collect()));
  if (pictureChanged && picture) body.set("image", picture, "picture");
  else if (pictureChanged) body.set("remove_image", "1");
  const decision = review.querySelector("[name=on_duplicate]:checked");
  if (decision) body.set("on_duplicate", decision.value);

  try {
    const saved = await current.save(body);
    close().onSaved(saved);
  } catch (error) {
    if (error.data?.duplicates) showDuplicates(error.data.duplicates);
    showError(review, "er", error);
  } finally {
    saving = button.disabled = false;
  }
}

/* ---------- Start-up ---------- */

export function startRecipeForm() {
  for (const { name, label, unit } of MACROS) {
    const tag = element("span", { className: "tag", id: `est-${name}`, textContent: "estimated" });
    const input = element("input", { type: "number", name, id: `r-${name}`, min: "0", step: "any", inputMode: "decimal" });
    input.setAttribute("aria-describedby", `est-${name} er-${name}`);
    input.addEventListener("input", () => {
      estimated.delete(name); // It's the user's number now.
      updateTotals();
      numbersChanged();
    });
    $("macro-fields").append(
      element(
        "div",
        { className: "field" },
        element("label", { htmlFor: input.id, textContent: `${label} (${unit})` }),
        input,
        tag,
        element("p", { className: "error", id: `er-${name}` }),
      ),
    );
  }

  review.addEventListener("submit", saveRecipe);
  // Enter in a one-line box shouldn't save a long form that's still being checked.
  review.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !event.target.matches("input")) return;
    event.preventDefault();
    if (event.target.id === "new-category") addOwnCategory();
  });
  field.servings.addEventListener("input", updateTotals);
  field.total_minutes.addEventListener("input", numbersChanged);
  $("add-category").addEventListener("click", addOwnCategory);
  $("add-ingredient-row").addEventListener("click", () => addIngredient().querySelector("input").focus());
  $("add-step-row").addEventListener("click", () => addStep().querySelector("textarea").focus());
  $("r-picture").addEventListener("change", ({ target }) => {
    if (target.files[0]) choosePicture(target.files[0]);
    target.value = "";
  });
  $("remove-picture").addEventListener("click", () => {
    choosePicture(null);
    $("r-picture").focus();
  });
  $("discard-recipe").addEventListener("click", closeRecipeForm);
  window.addEventListener("beforeunload", (event) => {
    if (current && hasChanges()) event.preventDefault();
  });
}
