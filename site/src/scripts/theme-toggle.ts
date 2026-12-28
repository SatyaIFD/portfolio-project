const darkIcon = document.getElementById("theme-toggle-dark-icon");
const lightIcon = document.getElementById("theme-toggle-light-icon");
const labelEl = document.getElementById("theme-toggle-label");
const toggleBtn = document.getElementById("theme-toggle");

function syncThemeUI(): void {
  const isDark = document.documentElement.classList.contains("dark");
  if (isDark) {
    lightIcon?.classList.remove("hidden");
    darkIcon?.classList.add("hidden");
    if (labelEl) labelEl.textContent = "Paper";
  } else {
    darkIcon?.classList.remove("hidden");
    lightIcon?.classList.add("hidden");
    if (labelEl) labelEl.textContent = "Dusk";
  }
}

syncThemeUI();

toggleBtn?.addEventListener("click", () => {
  const isCurrentlyDark = document.documentElement.classList.contains("dark");
  if (isCurrentlyDark) {
    document.documentElement.classList.remove("dark");
    localStorage.setItem("theme", "light");
  } else {
    document.documentElement.classList.add("dark");
    localStorage.setItem("theme", "dark");
  }
  syncThemeUI();
});
