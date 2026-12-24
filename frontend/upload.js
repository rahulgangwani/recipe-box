import { api } from "./api.js";
import { $ } from "./dom.js";
import { clearErrors, closeRecipeForm, openRecipeForm, showError } from "./recipe-form.js";
import { refreshUsage } from "./usage.js";

const chooser = $("upload-form");
const done = $("upload-done");

const REVIEW_HINTS = {
  pdf: "Check this against your PDF before saving.",
  link: "Check this against the web page before saving.",
  text: "Check this against the text you pasted before saving.",
  photo: "The AI worked this out from a photo, so the ingredients and amounts are its best guess. Correct anything that's wrong.",
};

function show(section) {
  for (const node of [chooser, done]) node.hidden = node !== section;
}

function selectSource(value) {
  chooser.elements.source.value = value;
  for (const panel of chooser.querySelectorAll("[data-source]")) {
    panel.hidden = panel.dataset.source !== value;
  }
  clearErrors(chooser);
}

async function readRecipe(event) {
  event.preventDefault();
  // Don't pay for a reading that has nowhere to go.
  if (!closeRecipeForm()) return;
  clearErrors(chooser);
  const chosen = chooser.elements.source.value;
  const body = new FormData();
  body.set("source", chosen);
  if (chosen === "link") body.set("url", chooser.elements.url.value);
  if (chosen === "text") body.set("text", chooser.elements.text.value);
  const file = { pdf: $("u-pdf"), photo: $("u-photo") }[chosen]?.files[0];
  if (file) body.set("file", file);

  const fieldset = $("upload-fields");
  fieldset.disabled = true;
  $("upload-status").hidden = false;
  try {
    const result = await api("/recipes/read", { method: "POST", body });
    await startReview(result);
  } catch (error) {
    fieldset.disabled = false;
    if (error.data?.suggest === "text") {
      selectSource("text");
      $("eu-form").textContent = error.message;
      chooser.elements.text.focus();
    } else {
      showError(chooser, "eu", error.field === "file" ? Object.assign(error, { field: chosen }) : error);
    }
  } finally {
    fieldset.disabled = false;
    $("upload-status").hidden = true;
    refreshUsage(); // Failed readings can cost money too.
  }
}

async function startReview({ recipe, image, duplicates, category_options }) {
  openRecipeForm({
    isNew: true,
    container: $("upload"),
    title: "Check the recipe",
    hint: REVIEW_HINTS[recipe.source],
    recipe,
    picture: image ? await (await fetch(image)).blob() : null,
    duplicates,
    categoryOptions: category_options,
    save: (body) => api("/recipes", { method: "POST", body }),
    onSaved(saved) {
      $("saved-name").textContent = `Saved ${saved.name}`;
      $("saved-path").textContent = `Recipes/${saved.json_path}`;
      $("view-saved").href = `#recipes/${saved.id}`;
      startOver(done);
      $("saved-name").focus();
    },
    onClose: () => startOver(chooser),
  });
  show(null);
}

function startOver(next) {
  chooser.reset();
  selectSource("pdf");
  show(next);
}

export function startUpload() {
  chooser.addEventListener("submit", readRecipe);
  chooser.addEventListener("change", ({ target }) => {
    if (target.name === "source") selectSource(target.value);
  });
  $("upload-another").addEventListener("click", () => show(chooser));
  selectSource("pdf");
}
