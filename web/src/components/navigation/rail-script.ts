/** Where this browser keeps whether you opened or closed the side rail. */
export const RAIL_KEY = "diadi-rail";

/**
 * Runs before the first paint (app/layout.tsx), so a rail you opened or closed
 * is already that way when the page shows. With no choice made, the window's
 * width decides, in CSS (the "rail-open" variant in tailwind.config.ts).
 */
export const RAIL_SCRIPT = `try{var r=localStorage.getItem("${RAIL_KEY}");if(r==="open"||r==="closed")document.documentElement.dataset.rail=r}catch(e){}`;
