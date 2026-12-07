(function () {
  "use strict";

  const THEME_KEY = "edumap_admin_theme";
  const SAVED_USER_KEY = "edumap_admin_saved_username";

  const themeBtn = document.getElementById("btn-theme-toggle");
  const form = document.getElementById("login-form");
  const usernameInput = document.getElementById("username");
  const passwordInput = document.getElementById("password");
  const togglePasswordBtn = document.getElementById("btn-toggle-password");
  const rememberCheck = document.getElementById("remember-username");
  const errorBox = document.getElementById("login-error");
  const submitBtn = document.getElementById("login-submit");

  if (togglePasswordBtn && passwordInput) {
    togglePasswordBtn.addEventListener("click", () => {
      const showing = passwordInput.type === "text";
      passwordInput.type = showing ? "password" : "text";
      togglePasswordBtn.textContent = showing ? "표시" : "숨김";
      togglePasswordBtn.setAttribute("aria-pressed", showing ? "false" : "true");
      togglePasswordBtn.setAttribute("aria-label", showing ? "비밀번호 표시" : "비밀번호 숨김");
      passwordInput.focus();
    });
  }

  function applyTheme(theme) {
    const next = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    themeBtn.textContent = next === "light" ? "🌙 다크" : "☀️ 라이트";
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch (_e) {}
  }

  const initialTheme = document.documentElement.getAttribute("data-theme") || "dark";
  applyTheme(initialTheme);
  themeBtn.addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme") || "dark";
    applyTheme(cur === "light" ? "dark" : "light");
  });

  // 저장된 아이디 복원
  try {
    const savedUser = localStorage.getItem(SAVED_USER_KEY);
    if (savedUser) {
      usernameInput.value = savedUser;
      rememberCheck.checked = true;
      passwordInput.focus();
    } else {
      usernameInput.focus();
    }
  } catch (_e) {
    usernameInput.focus();
  }

  function showError(msg) {
    errorBox.textContent = msg;
    errorBox.classList.remove("hidden");
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errorBox.classList.add("hidden");
    submitBtn.disabled = true;
    submitBtn.textContent = "인증 중...";

    const username = usernameInput.value.trim();
    const password = passwordInput.value;

    try {
      const resp = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      const data = await resp.json().catch(() => ({}));
      if (resp.ok && data.ok) {
        try {
          if (rememberCheck.checked && username) {
            localStorage.setItem(SAVED_USER_KEY, username);
          } else {
            localStorage.removeItem(SAVED_USER_KEY);
          }
        } catch (_e) {}
        window.location.href = "/";
        return;
      }
      showError(data.message || "아이디 또는 비밀번호를 확인해 주세요.");
      passwordInput.select();
    } catch (_err) {
      showError("서버와 통신할 수 없습니다. 잠시 후 다시 시도해 주세요.");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "로그인";
    }
  });
})();
