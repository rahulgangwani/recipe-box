import assert from "node:assert/strict";
import { test } from "node:test";
import { criteria, emptyFilters, findRecipes } from "../frontend/filters.js";

const GROUPS = [
  { name: "Meal", categories: ["Breakfast", "Lunch", "Dinner"] },
  { name: "Diet and health", categories: ["Healthy", "Vegan", "Gluten-free"] },
  { name: "Cuisine", categories: ["Cajun", "Italian"] },
];
const recipe = (id, name, props = {}) => ({
  id, name, difficulty: "", total_minutes: null, categories: [], ingredients: [], ...props,
  macros: { calories: 400, fat_g: 10, protein_g: 20, carbs_g: 40, fiber_g: 5, ...props.macros },
});
const RECIPES = [
  recipe(1, "Veggie Omelet", {
    difficulty: "Easy", total_minutes: 15, categories: ["Breakfast", "Healthy"],
    ingredients: ["eggs", "tomato"], macros: { calories: 300, protein_g: 24 },
  }),
  recipe(2, "Jambalaya", {
    difficulty: "Medium", total_minutes: 40, categories: ["Dinner", "Cajun"],
    ingredients: ["chicken breast", "rice"], macros: { calories: 588, protein_g: 42 },
  }),
  recipe(3, "Oat Bowl", {
    difficulty: "Easy", categories: ["Breakfast", "Healthy", "Vegan"],
    ingredients: ["oats", "peanut butter"], macros: { protein_g: 12 },
  }),
];
const find = (filters) => findRecipes(RECIPES, { ...emptyFilters(), ...filters }, GROUPS);
const ids = (filters) => find(filters).matches.map(({ id }) => id);

test("no filters shows everything, newest first", () => assert.deepEqual(ids({}), [3, 2, 1]));

test("filters combine", () => {
  assert.deepEqual(ids({ categories: ["Breakfast"] }), [3, 1]);
  assert.deepEqual(ids({ categories: ["Breakfast"], difficulties: ["Easy"], max_minutes: 15 }), [1]);
  assert.deepEqual(ids({ categories: ["Breakfast"], min: { protein_g: 24 } }), [1]);
  assert.deepEqual(ids({ max: { calories: 400 }, min: { calories: 400 } }), [3]);
});

test("any meal, any difficulty, but every diet", () => {
  assert.deepEqual(ids({ categories: ["Breakfast", "Dinner"] }), [3, 2, 1]);
  assert.deepEqual(ids({ difficulties: ["Easy", "Medium"] }), [3, 2, 1]);
  assert.deepEqual(ids({ categories: ["Healthy", "Vegan"] }), [3]);
});

test("search covers names and ingredients, singular or plural", () => {
  assert.deepEqual(ids({ search: "jamb" }), [2]);
  assert.deepEqual(ids({ search: "Tomatoes egg" }), [1]);
  assert.deepEqual(ids({ search: "peas" }), []);
  assert.deepEqual(ids({ search: "chicken omelet" }), []);
  assert.deepEqual(ids({ search: " ,, " }), [3, 2, 1]);
});

test("sorting, with unknown times last", () => {
  assert.deepEqual(ids({ sort: "name" }), [2, 3, 1]);
  assert.deepEqual(ids({ sort: "quickest" }), [1, 2, 3]);
  assert.deepEqual(ids({ sort: "protein" }), [2, 1, 3]);
  assert.deepEqual(ids({ sort: "calories" }), [1, 3, 2]);
});

test("fewest missing ingredients first, with unknowns last", () => {
  const missing = { 1: [{}, {}], 2: [], 3: null };
  const recipes = RECIPES.map((r) => ({ ...r, missing: missing[r.id] }));
  const sorted = findRecipes(recipes, { ...emptyFilters(), sort: "missing" }, GROUPS).matches;
  assert.deepEqual(sorted.map(({ id }) => id), [2, 1, 3]);
  assert.deepEqual(ids({ sort: "missing" }), [2, 3, 1]); // By name when nothing is known.
});

test("without a match, the closest come first and say what they miss", () => {
  const { matches, closest } = find({ categories: ["Healthy", "Breakfast"], min: { protein_g: 30 } });
  assert.deepEqual(matches, []);
  assert.deepEqual(closest.map(({ recipe, misses }) => [recipe.id, misses]), [
    [1, ["24 g protein, not at least 30"]],
    [3, ["12 g protein, not at least 30"]],
    [2, ["Not marked Breakfast", "Not marked Healthy"]],
  ]);
});

test("recipes with nothing in common are not called close", () => {
  assert.deepEqual(find({ search: "pizza" }).closest, []);
  assert.deepEqual(find({ categories: ["Italian"], difficulties: ["Hard"] }).closest, []);
});

test("every miss is explained", () => {
  const { closest } = find({ difficulties: ["Hard"], max_minutes: 10, max: { calories: 100 } });
  assert.deepEqual(closest[0].misses, ["Rated Easy", "Takes 15 min, not 10 or less", "300 kcal, not at most 100"]);
  assert.ok(find({ max_minutes: 10, categories: ["Vegan"] }).closest[0].misses.includes("Total time not set"));
});

test("each label removes only its own filter", () => {
  let filters = {
    ...emptyFilters(), search: "egg", categories: ["Breakfast", "Vegan"], difficulties: ["Easy"],
    max_minutes: 30, min: { protein_g: 30 }, max: { protein_g: 50, calories: 0 },
  };
  const { labels } = criteria(filters, GROUPS);
  assert.deepEqual(labels.map(({ label }) => label), [
    "“egg”", "Breakfast", "Vegan", "Easy", "30 min or less",
    "At most 0 kcal", "At least 30 g protein", "At most 50 g protein",
  ]);
  assert.deepEqual(labels[6].clear(filters), { ...filters, min: {} });
  for (const { clear } of labels) filters = clear(filters);
  assert.deepEqual(filters, emptyFilters());
});
