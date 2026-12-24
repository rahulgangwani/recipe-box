const MAX_SUGGESTIONS = 6;

// Names that start with the typed text come first, then names with a later word
// that does ("chi" finds "Chicken breast" before "Ground chicken").
export function findSuggestions(typed, candidates) {
  const query = typed.trim().toLowerCase().replace(/\s+/g, " ");
  if (!query) return [];
  const starts = [];
  const contains = [];
  const seen = new Set();
  for (const candidate of candidates) {
    const text = candidate.text.toLowerCase();
    if (seen.has(text)) continue;
    seen.add(text);
    if (text.startsWith(query)) starts.push(candidate);
    else if (text.includes(` ${query}`)) contains.push(candidate);
  }
  return [...starts, ...contains].slice(0, MAX_SUGGESTIONS);
}

// Suggests names under a text field. Typing anything else is still allowed.
export function addAutocomplete(input, list, getCandidates) {
  let active = -1;

  function close() {
    list.hidden = true;
    active = -1;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }

  function setActive(index) {
    active = index;
    [...list.children].forEach((option, i) => option.setAttribute("aria-selected", String(i === index)));
    if (index < 0) input.removeAttribute("aria-activedescendant");
    else input.setAttribute("aria-activedescendant", list.children[index].id);
  }

  function choose(text) {
    input.value = text;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    close();
  }

  function show() {
    const suggestions = findSuggestions(input.value, getCandidates());
    const options = suggestions.map(({ text, note }, i) => {
      const option = document.createElement("li");
      option.id = `${list.id}-${i}`;
      option.setAttribute("role", "option");
      option.append(text);
      if (note) option.append(Object.assign(document.createElement("small"), { textContent: note }));
      option.addEventListener("click", () => choose(text));
      return option;
    });
    list.replaceChildren(...options);
    if (!options.length) {
      close();
      return;
    }
    setActive(-1);
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
  }

  input.addEventListener("input", show);
  input.addEventListener("blur", close);
  // Keep focus in the field while an option is clicked, so blur doesn't close the list first.
  list.addEventListener("mousedown", (event) => event.preventDefault());
  input.addEventListener("keydown", (event) => {
    if (event.isComposing) return;
    const count = list.children.length;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      if (list.hidden) show();
      if (list.hidden) return;
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive(active < 0 ? (step > 0 ? 0 : list.children.length - 1) : (active + step + count) % count);
    } else if (event.key === "Enter") {
      if (active >= 0) {
        event.preventDefault(); // Pick the suggestion instead of saving the form.
        choose(list.children[active].firstChild.textContent);
      } else {
        close();
      }
    } else if (event.key === "Escape" && !list.hidden) {
      event.preventDefault(); // Close the suggestions, not the whole form.
      close();
    }
  });
}
