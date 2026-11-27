const viewer = document.getElementById("zoom-view");
if (typeof viewer.showModal === "function") {
    const enlarged = viewer.querySelector("img");
    const pan = viewer.querySelector(".pan");
    for (const button of document.querySelectorAll("figure .zoom")) {
        button.hidden = false;
        button.addEventListener("click", () => {
            const figure = button.closest("figure").querySelector("img");
            enlarged.src = figure.src;
            enlarged.alt = figure.alt;
            viewer.showModal();
            pan.scrollTo(0, 0);
        });
    }
    viewer.addEventListener("close", () => enlarged.removeAttribute("src"));
}
let closedForScreen = [];
window.addEventListener("beforeprint", () => {
    closedForScreen = [...document.querySelectorAll("details:not([open])")];
    for (const panel of closedForScreen) panel.open = true;
});
window.addEventListener("afterprint", () => {
    for (const panel of closedForScreen) panel.open = false;
    closedForScreen = [];
});
