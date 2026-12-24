// Which recipes match the filters, and what the others miss. No page code here, so it can be tested alone.

export const MACROS = [
  { name: "calories", label: "Calories", unit: "kcal" },
  { name: "fat_g", label: "Fat", unit: "g" },
  { name: "protein_g", label: "Protein", unit: "g" },
  { name: "carbs_g", label: "Carbs", unit: "g" },
  { name: "fiber_g", label: "Fiber", unit: "g" },
];

// A recipe needs any one of the chosen meals or cuisines, but all of the other categories.
const ANY_OF = ["Meal", "Cuisine"];
const CLOSEST = 3;

export function emptyFilters() {
  return { search: "", categories: [], difficulties: [], max_minutes: null, min: {}, max: {}, sort: "newest" };
}

const amount = (value, { label, unit }) =>
  unit === "g" ? `${value} g ${label.toLowerCase()}` : `${value} ${unit}`;

const quoteWords = (search) => search.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
const singular = (word) => (word.length > 3 ? word.replace(/(?<=o)es$|(?<!s)s$/, "") : word);

function mentions(recipe, word) {
  const words = quoteWords([recipe.name, ...recipe.ingredients].join(" "));
  return words.some((other) => other.includes(word) || singular(other) === singular(word));
}

const byName = (a, b) => a.name.localeCompare(b.name);
const last = (value) => value ?? Number.MAX_VALUE; // Not Infinity, which can't be subtracted from itself.
const SORTS = {
  newest: (a, b) => b.id - a.id,
  name: byName,
  quickest: (a, b) => last(a.total_minutes) - last(b.total_minutes) || byName(a, b),
  protein: (a, b) => b.macros.protein_g - a.macros.protein_g || byName(a, b),
  calories: (a, b) => a.macros.calories - b.macros.calories || byName(a, b),
  missing: (a, b) => last(a.missing?.length) - last(b.missing?.length) || byName(a, b),
};

/** Each filter in use as { label, test, clear }. `test` returns null, or { text, size } for a miss. */
export function criteria(filters, groups = []) {
  const list = [];
  const add = (label, clear, test) => list.push({ label, clear, test });
  const without = (key, value) => (f) => ({ ...f, [key]: f[key].filter((item) => item !== value) });

  for (const word of new Set(quoteWords(filters.search))) {
    add(null, null, (r) => (mentions(r, word) ? null : { text: `Doesn't mention “${word}”`, size: 1 }));
  }

  const anyOf = ANY_OF.map((name) => groups.find((group) => group.name === name)?.categories ?? []);
  const single = filters.categories.filter((name) => !anyOf.some((names) => names.includes(name)));
  const sets = [...anyOf.map((names) => filters.categories.filter((n) => names.includes(n))), ...single.map((n) => [n])];
  for (const names of sets.filter((set) => set.length)) {
    add(null, null, (r) =>
      names.some((name) => r.categories.includes(name))
        ? null
        : { text: `Not marked ${names.join(" or ")}`, size: 1 },
    );
  }

  if (filters.difficulties.length) {
    add(null, null, (r) => {
      if (filters.difficulties.includes(r.difficulty)) return null;
      return { text: r.difficulty ? `Rated ${r.difficulty}` : "Difficulty not rated", size: 1 };
    });
  }

  if (filters.max_minutes !== null) {
    const limit = filters.max_minutes;
    add(`${limit} min or less`, (f) => ({ ...f, max_minutes: null }), (r) => {
      if (r.total_minutes === null) return { text: "Total time not set", size: 1 };
      if (r.total_minutes <= limit) return null;
      return { text: `Takes ${r.total_minutes} min, not ${limit} or less`, size: gap(r.total_minutes, limit) };
    });
  }

  for (const macro of MACROS) {
    for (const [side, words] of [["min", "at least"], ["max", "at most"]]) {
      const limit = filters[side][macro.name];
      if (limit === undefined) continue;
      const clear = (f) => {
        const { [macro.name]: _, ...rest } = f[side];
        return { ...f, [side]: rest };
      };
      add(`${words} ${amount(limit, macro)}`.replace(/^a/, "A"), clear, (r) => {
        const value = r.macros[macro.name];
        if (side === "min" ? value >= limit : value <= limit) return null;
        return { text: `${amount(value, macro)}, not ${words} ${limit}`, size: gap(value, limit) };
      });
    }
  }

  // Search, category and difficulty tests group several choices, so their labels are separate.
  const labels = [
    ...(filters.search.trim() ? [{ label: `“${filters.search.trim()}”`, clear: (f) => ({ ...f, search: "" }) }] : []),
    ...filters.categories.map((name) => ({ label: name, clear: without("categories", name) })),
    ...filters.difficulties.map((name) => ({ label: name, clear: without("difficulties", name) })),
    ...list.filter(({ label }) => label),
  ];
  return { tests: list.map(({ test }) => test), labels };
}

const gap = (value, limit) => Math.min(1, Math.abs(value - limit) / Math.max(limit, 1));

/** Recipes that match, or if none do, the closest ones with what each one misses. */
export function findRecipes(recipes, filters, groups) {
  const { tests } = criteria(filters, groups);
  const judged = recipes.map((recipe) => {
    const misses = tests.map((test) => test(recipe)).filter(Boolean);
    return { recipe, misses: misses.map(({ text }) => text), size: misses.reduce((sum, miss) => sum + miss.size, 0) };
  });
  const compare = SORTS[filters.sort] ?? SORTS.newest;
  const matches = judged.filter(({ misses }) => !misses.length).map(({ recipe }) => recipe).sort(compare);
  if (matches.length) return { matches, closest: [] };
  const closest = judged
    .filter(({ size }) => size < tests.length) // Leaves out recipes with nothing in common.
    .sort((a, b) => a.size - b.size || compare(a.recipe, b.recipe))
    .slice(0, CLOSEST)
    .map(({ recipe, misses }) => ({ recipe, misses }));
  return { matches, closest };
}
