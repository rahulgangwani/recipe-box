// The open tab, and recipe if any, are kept in the URL (#recipes/2) so they survive
// reloads and the back button. Anything that shows a route listens for "popstate".
export function go(route) {
  if (location.hash !== `#${route}`) history.pushState(null, "", `#${route}`);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

export const currentRoute = () => location.hash.slice(1).split("/");
