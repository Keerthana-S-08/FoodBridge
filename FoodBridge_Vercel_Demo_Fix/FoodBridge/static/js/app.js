function toggleNgoFields() {
  const role = document.getElementById("role");
  const fields = document.getElementById("ngo-fields");
  if (role && fields) fields.classList.toggle("hidden", role.value !== "ngo");
}
document.addEventListener("DOMContentLoaded", () => {
  toggleNgoFields();
  const tabs = document.querySelectorAll(".tab[data-tab]");
  tabs.forEach(button => button.addEventListener("click", () => {
    const parent = button.closest("main");
    parent.querySelectorAll(".tab[data-tab]").forEach(tab => tab.classList.remove("active"));
    parent.querySelectorAll(".tab-panel").forEach(panel => panel.classList.add("hidden"));
    button.classList.add("active");
    const target = parent.querySelector("#" + button.dataset.tab);
    if (target) target.classList.remove("hidden");
  }));

  // Address lookup & browser current location for ALL forms with .location-tools
  // (Donor registration, NGO registration, and New food donation form).
  document.querySelectorAll(".location-tools").forEach(tools => {
    tools.classList.remove("hidden");
    const scope = tools.closest("form") || document;
    const addressInput = tools.dataset.addressInput
      ? scope.querySelector(tools.dataset.addressInput)
      : scope.querySelector('input[name="address"]');
    const latitudeInput = tools.dataset.latInput
      ? scope.querySelector(tools.dataset.latInput)
      : scope.querySelector('input[name="latitude"]');
    const longitudeInput = tools.dataset.lngInput
      ? scope.querySelector(tools.dataset.lngInput)
      : scope.querySelector('input[name="longitude"]');
    const geocodeButton = tools.querySelector(".js-geocode-address-btn");
    const currentLocationButton = tools.querySelector(".js-current-location-btn");
    const geocodeStatus = tools.querySelector(".js-geocode-status");

    if (currentLocationButton && latitudeInput && longitudeInput && geocodeStatus) {
      currentLocationButton.addEventListener("click", () => {
        if (!navigator.geolocation) {
          geocodeStatus.textContent = "Your browser does not support location access. Please enter your address instead.";
          return;
        }
        currentLocationButton.disabled = true;
        currentLocationButton.textContent = "Getting current location...";
        geocodeStatus.textContent = "Please allow location access in your browser when prompted.";
        navigator.geolocation.getCurrentPosition(async position => {
          const latitude = position.coords.latitude;
          const longitude = position.coords.longitude;
          latitudeInput.value = latitude.toFixed(6);
          longitudeInput.value = longitude.toFixed(6);
          geocodeStatus.textContent = "Current coordinates added. Looking up the nearby address...";
          try {
            const response = await fetch("/reverse-geocode", {
              method: "POST",
              headers: {"Content-Type": "application/json"},
              body: JSON.stringify({latitude, longitude})
            });
            const result = await response.json();
            if (response.ok && result.success && result.address && addressInput) {
              addressInput.value = result.address;
              geocodeStatus.textContent = "Current location added and address filled: " + result.address;
            } else {
              geocodeStatus.textContent = "Current coordinates added. You can enter or edit your address manually.";
            }
          } catch (_) {
            geocodeStatus.textContent = "Current coordinates added. Address lookup was unavailable; you can enter the address manually.";
          } finally {
            currentLocationButton.disabled = false;
            currentLocationButton.textContent = "Use my current location";
          }
        }, error => {
          const messages = {
            1: "Location permission was denied. Allow location access or use the address option.",
            2: "Your current location is unavailable. Please try again or use the address option.",
            3: "Location request timed out. Please try again or use the address option."
          };
          geocodeStatus.textContent = messages[error.code] || "Could not get your location. Please use the address option.";
          currentLocationButton.disabled = false;
          currentLocationButton.textContent = "Use my current location";
        }, {enableHighAccuracy: true, timeout: 15000, maximumAge: 60000});
      });
    }

    if (geocodeButton && addressInput && latitudeInput && longitudeInput && geocodeStatus) {
      geocodeButton.addEventListener("click", async () => {
        const address = addressInput.value.trim();
        if (address.length < 5) {
          geocodeStatus.textContent = "Please enter a complete address first.";
          return;
        }
        geocodeButton.disabled = true;
        geocodeButton.textContent = "Finding coordinates...";
        geocodeStatus.textContent = "Searching the address. Please wait...";
        try {
          const response = await fetch("/geocode-address", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({address})
          });
          const result = await response.json();
          if (!response.ok || !result.success) {
            throw new Error(result.message || "Address could not be located.");
          }
          latitudeInput.value = result.latitude;
          longitudeInput.value = result.longitude;
          geocodeStatus.textContent = "Location found: " + (result.display_name || "coordinates added") +
            ". Please verify the coordinates before submitting.";
        } catch (error) {
          geocodeStatus.textContent = error.message || "Unable to find this address. You can enter coordinates manually.";
        } finally {
          geocodeButton.disabled = false;
          geocodeButton.textContent = "Use entered address";
        }
      });
    }
  });

  // Feature 4: Show/hide password eye icon toggle (independent per field).
  document.querySelectorAll(".password-toggle").forEach(button => {
    button.addEventListener("click", () => {
      const wrapper = button.closest(".password-field");
      const input = wrapper ? wrapper.querySelector("input") : null;
      if (!input) return;
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      button.setAttribute("aria-pressed", String(!showing));
      button.setAttribute("aria-label", showing ? "Show password" : "Hide password");
      button.setAttribute("title", showing ? "Show password" : "Hide password");
      const eyeOpen = button.querySelector(".icon-eye");
      const eyeOff = button.querySelector(".icon-eye-off");
      if (eyeOpen && eyeOff) {
        eyeOpen.classList.toggle("hidden", !showing);
        eyeOff.classList.toggle("hidden", showing);
      }
    });
  });

  // Feature 1: Client-side match validation on Reset Password form.
  const resetForm = document.getElementById("reset-password-form");
  if (resetForm) {
    resetForm.addEventListener("submit", event => {
      const newPwd = document.getElementById("new_password");
      const confirmPwd = document.getElementById("confirm_password");
      const errorEl = document.getElementById("reset-password-error");
      if (!newPwd || !confirmPwd || !errorEl) return;
      if (newPwd.value !== confirmPwd.value) {
        event.preventDefault();
        errorEl.textContent = "New Password and Confirm Password do not match.";
        errorEl.classList.remove("hidden");
        confirmPwd.focus();
      } else if (newPwd.value.length < 8) {
        event.preventDefault();
        errorEl.textContent = "Password must be at least 8 characters long.";
        errorEl.classList.remove("hidden");
        newPwd.focus();
      } else {
        errorEl.classList.add("hidden");
      }
    });
  }

  // Feature 3: Frontend validation for mandatory Food Safety Declaration.
  const declarationCheckbox = document.getElementById("donor_declaration");
  const declarationError = document.getElementById("declaration-error");
  if (declarationCheckbox) {
    const donationForm = declarationCheckbox.closest("form");
    declarationCheckbox.addEventListener("change", () => {
      if (declarationCheckbox.checked && declarationError) {
        declarationError.classList.add("hidden");
      }
    });
    if (donationForm) {
      donationForm.addEventListener("submit", event => {
        if (!declarationCheckbox.checked) {
          event.preventDefault();
          if (declarationError) declarationError.classList.remove("hidden");
          declarationCheckbox.focus();
        }
      });
    }
  }

  // Feature 2: Notification bell dropdown + Flask-SocketIO real-time updates.
  const notifWrap = document.getElementById("notif-wrap");
  const notifBellBtn = document.getElementById("notif-bell-btn");
  const notifBadge = document.getElementById("notif-badge");
  const notifDropdown = document.getElementById("notif-dropdown");
  const notifList = document.getElementById("notif-list");
  const notifMarkAllBtn = document.getElementById("notif-mark-all");
  const toastContainer = document.getElementById("toast-container");

  function setUnreadBadge(count) {
    if (!notifBadge) return;
    const safeCount = Math.max(0, Number(count) || 0);
    notifBadge.textContent = String(safeCount);
    notifBadge.classList.toggle("hidden", safeCount === 0);
  }

  function showToast(message) {
    if (!toastContainer) return;
    const toast = document.createElement("div");
    toast.className = "toast-item";
    const title = document.createElement("strong");
    title.textContent = "New notification";
    const body = document.createElement("span");
    body.textContent = message;
    toast.appendChild(title);
    toast.appendChild(body);
    toast.addEventListener("click", () => {
      toast.remove();
      if (notifBellBtn && notifDropdown && notifDropdown.classList.contains("hidden")) {
        notifBellBtn.click();
      }
    });
    toastContainer.appendChild(toast);
    setTimeout(() => toast.remove(), 6000);
  }

  function formatNotifTime(value) {
    if (!value) return "";
    const iso = value.includes("T") ? value : value.replace(" ", "T") + "Z";
    const parsed = new Date(iso);
    if (Number.isNaN(parsed.getTime())) return value;
    return parsed.toLocaleString();
  }

  function createNotifElement(item) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "notif-item" + (item.is_read ? "" : " unread");
    button.dataset.id = String(item.notification_id);

    const msgEl = document.createElement("p");
    msgEl.className = "notif-msg";
    msgEl.textContent = item.notification_message;

    const timeEl = document.createElement("span");
    timeEl.className = "notif-time";
    timeEl.textContent = formatNotifTime(item.created_at);

    button.appendChild(msgEl);
    button.appendChild(timeEl);
    button.addEventListener("click", async () => {
      if (!button.classList.contains("unread")) return;
      try {
        const res = await fetch(`/api/notifications/${item.notification_id}/read`, { method: "POST" });
        if (res.ok) {
          const data = await res.json();
          button.classList.remove("unread");
          setUnreadBadge(data.unread_count);
        }
      } catch (_) {}
    });
    return button;
  }

  function renderNotifications(items) {
    if (!notifList) return;
    notifList.innerHTML = "";
    if (!items || items.length === 0) {
      const empty = document.createElement("div");
      empty.className = "notif-empty";
      empty.textContent = "No notifications yet.";
      notifList.appendChild(empty);
      return;
    }
    items.forEach(item => notifList.appendChild(createNotifElement(item)));
  }

  async function loadNotifications() {
    if (!notifList) return;
    try {
      const res = await fetch("/api/notifications", { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      setUnreadBadge(data.unread_count);
      renderNotifications(data.notifications);
    } catch (_) {
      notifList.innerHTML = "";
      const err = document.createElement("div");
      err.className = "notif-empty";
      err.textContent = "Could not load notifications.";
      notifList.appendChild(err);
    }
  }

  if (notifBellBtn && notifDropdown) {
    notifBellBtn.addEventListener("click", event => {
      event.stopPropagation();
      const willOpen = notifDropdown.classList.contains("hidden");
      notifDropdown.classList.toggle("hidden", !willOpen);
      notifBellBtn.setAttribute("aria-expanded", String(willOpen));
      if (willOpen) loadNotifications();
    });

    document.addEventListener("click", event => {
      if (notifWrap && !notifWrap.contains(event.target)) {
        notifDropdown.classList.add("hidden");
        notifBellBtn.setAttribute("aria-expanded", "false");
      }
    });

    if (notifMarkAllBtn) {
      notifMarkAllBtn.addEventListener("click", async () => {
        try {
          const res = await fetch("/api/notifications/read-all", { method: "POST" });
          if (res.ok) {
            setUnreadBadge(0);
            notifList.querySelectorAll(".notif-item.unread").forEach(el => el.classList.remove("unread"));
          }
        } catch (_) {}
      });
    }

    if (typeof io === "function") {
      const socket = io();
      socket.on("unread_count", data => {
        if (data && typeof data.unread_count === "number") {
          setUnreadBadge(data.unread_count);
        }
      });
      socket.on("new_notification", data => {
        if (!data) return;
        setUnreadBadge(data.unread_count);
        showToast(data.notification_message);
        if (notifDropdown && !notifDropdown.classList.contains("hidden")) {
          const empty = notifList.querySelector(".notif-empty");
          if (empty) empty.remove();
          notifList.prepend(createNotifElement(data));
        }
      });
    }
  }

  // Google-Forms-style inline required field validation for .fb-validate-form.
  function getFieldLabelText(field) {
    const label = field.closest("label");
    if (!label) return "this field";
    const textEl = label.querySelector(".label-text");
    const raw = (textEl ? textEl.textContent : label.textContent) || "";
    return raw.replace(/\*/g, "").replace(/\(optional\)/i, "").trim() || "this field";
  }

  function clearFieldError(field) {
    if (!field) return;
    field.classList.remove("field-invalid");
    field.removeAttribute("aria-invalid");
    const container = field.closest(".password-field") || field;
    const label = field.closest("label");
    const next = container.nextElementSibling;
    if (next && next.classList.contains("field-error")) {
      next.remove();
    } else if (label) {
      const err = label.querySelector(".field-error");
      if (err) err.remove();
    }
    if (field.id === "donor_declaration") {
      const box = document.getElementById("food-safety-declaration");
      if (box) box.classList.remove("declaration-invalid");
      const declErr = document.getElementById("declaration-error");
      if (declErr) declErr.classList.add("hidden");
    }
  }

  function showFieldError(field, message) {
    if (field.id === "donor_declaration") {
      const box = document.getElementById("food-safety-declaration");
      if (box) box.classList.add("declaration-invalid");
      const declErr = document.getElementById("declaration-error");
      if (declErr) {
        declErr.textContent = message;
        declErr.classList.remove("hidden");
      }
      field.setAttribute("aria-invalid", "true");
      return;
    }
    clearFieldError(field);
    field.classList.add("field-invalid");
    field.setAttribute("aria-invalid", "true");
    const err = document.createElement("span");
    err.className = "field-error";
    err.setAttribute("role", "alert");
    err.textContent = message;
    const container = field.closest(".password-field") || field;
    container.insertAdjacentElement("afterend", err);
  }

  function validateRequiredField(field) {
    if (field.disabled || field.closest(".hidden")) return true;
    if (field.type === "checkbox") {
      if (!field.checked) {
        showFieldError(field, "Please agree to the Food Safety Declaration before submitting your donation.");
        return false;
      }
      clearFieldError(field);
      return true;
    }
    const labelName = getFieldLabelText(field);
    const val = (field.value || "").trim();
    if (!val) {
      showFieldError(field, `This field is required. Please enter ${labelName.toLowerCase()}.`);
      return false;
    }
    if (field.type === "email" && !field.validity.valid) {
      showFieldError(field, "Please enter a valid email address.");
      return false;
    }
    const minLen = Number(field.getAttribute("minlength") || 0);
    if (minLen > 0 && field.value.length < minLen) {
      showFieldError(field, `${labelName} must be at least ${minLen} characters.`);
      return false;
    }
    if (field.type === "number" && field.hasAttribute("min")) {
      const minVal = Number(field.getAttribute("min"));
      if (Number.isNaN(Number(val)) || Number(val) < minVal) {
        showFieldError(field, `${labelName} must be at least ${minVal}.`);
        return false;
      }
    }
    clearFieldError(field);
    return true;
  }

  // Reusable popup modal for missing required fields.
  const valModal = document.getElementById("fb-validation-modal");
  const valModalMsg = document.getElementById("fb-modal-message");
  const valModalList = document.getElementById("fb-modal-list");
  const valModalClose = document.getElementById("fb-modal-close");
  let pendingFocusField = null;

  function closeValidationModal() {
    if (!valModal) return;
    valModal.classList.add("hidden");
    if (pendingFocusField) {
      pendingFocusField.scrollIntoView({ behavior: "smooth", block: "center" });
      pendingFocusField.focus({ preventScroll: true });
      pendingFocusField = null;
    }
  }

  function openValidationModal(missingLabels, firstField) {
    if (!valModal || !valModalMsg || !valModalList) return false;
    pendingFocusField = firstField || null;
    valModalMsg.textContent = missingLabels.length === 1
      ? "This form cannot be submitted yet. Please fill in the required field marked with *:"
      : "This form cannot be submitted yet. Please fill in the following required fields marked with *:";
    valModalList.innerHTML = "";
    missingLabels.forEach(item => {
      const li = document.createElement("li");
      li.textContent = item;
      valModalList.appendChild(li);
    });
    valModal.classList.remove("hidden");
    if (valModalClose) valModalClose.focus();
    return true;
  }

  if (valModal && valModalClose) {
    valModalClose.addEventListener("click", closeValidationModal);
    valModal.addEventListener("click", event => {
      if (event.target === valModal) closeValidationModal();
    });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && !valModal.classList.contains("hidden")) {
        closeValidationModal();
      }
    });
  }

  document.querySelectorAll("form.fb-validate-form").forEach(form => {
    form.setAttribute("novalidate", "novalidate");

    const getRequiredFields = () => Array.from(form.querySelectorAll("[required]"));

    const ensureSummary = () => {
      let summary = form.querySelector(".form-error-summary");
      if (!summary) {
        summary = document.createElement("div");
        summary.className = "form-error-summary hidden";
        summary.setAttribute("role", "alert");
        const legend = form.querySelector(".required-legend");
        if (legend) {
          legend.insertAdjacentElement("afterend", summary);
        } else {
          form.prepend(summary);
        }
      }
      return summary;
    };

    const updateSummaryVisibility = () => {
      const summary = form.querySelector(".form-error-summary");
      if (!summary) return;
      const hasErrors = form.querySelector(".field-invalid, .declaration-invalid");
      if (!hasErrors) summary.classList.add("hidden");
    };

    getRequiredFields().forEach(field => {
      const evt = (field.type === "checkbox" || field.tagName === "SELECT") ? "change" : "input";
      field.addEventListener(evt, () => {
        if (field.classList.contains("field-invalid") || field.getAttribute("aria-invalid") === "true") {
          validateRequiredField(field);
          updateSummaryVisibility();
        }
      });
    });

    form.addEventListener("submit", event => {
      let firstInvalid = null;
      const missingLabels = [];

      getRequiredFields().forEach(field => {
        const ok = validateRequiredField(field);
        if (!ok) {
          missingLabels.push(
            field.id === "donor_declaration"
              ? "Food Safety Declaration (checkbox)"
              : getFieldLabelText(field)
          );
          if (!firstInvalid) firstInvalid = field;
        }
      });

      if (form.id === "reset-password-form") {
        const newPwd = document.getElementById("new_password");
        const confirmPwd = document.getElementById("confirm_password");
        if (newPwd && confirmPwd && newPwd.value && confirmPwd.value && newPwd.value !== confirmPwd.value) {
          showFieldError(confirmPwd, "New Password and Confirm Password do not match.");
          missingLabels.push("Confirm Password (must match New Password)");
          if (!firstInvalid) firstInvalid = confirmPwd;
        }
      }

      if (missingLabels.length > 0) {
        event.preventDefault();
        event.stopImmediatePropagation();
        const summary = ensureSummary();
        summary.textContent = missingLabels.length === 1
          ? "Please complete the highlighted required field marked with * before submitting."
          : `Please complete the ${missingLabels.length} highlighted required fields marked with * before submitting.`;
        summary.classList.remove("hidden");
        const showedModal = openValidationModal(missingLabels, firstInvalid);
        if (!showedModal && firstInvalid) {
          firstInvalid.scrollIntoView({ behavior: "smooth", block: "center" });
          firstInvalid.focus({ preventScroll: true });
        }
      } else {
        const summary = form.querySelector(".form-error-summary");
        if (summary) summary.classList.add("hidden");
      }
    }, true);
  });

  // Subtle interactive mouse parallax on the landing hero background.
  const heroSection = document.querySelector(".hero");
  if (heroSection && window.matchMedia && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    heroSection.addEventListener("mousemove", event => {
      const rect = heroSection.getBoundingClientRect();
      const nx = (event.clientX - rect.left) / rect.width - 0.5;
      const ny = (event.clientY - rect.top) / rect.height - 0.5;
      heroSection.style.setProperty("--parallax-x", `${(-nx * 14).toFixed(1)}px`);
      heroSection.style.setProperty("--parallax-y", `${(-ny * 10).toFixed(1)}px`);
    });
    heroSection.addEventListener("mouseleave", () => {
      heroSection.style.setProperty("--parallax-x", "0px");
      heroSection.style.setProperty("--parallax-y", "0px");
    });
  }
});
function filterFoodCards() {
  const query = (document.getElementById("food-search")?.value || "").toLowerCase();
  document.querySelectorAll(".food-item").forEach(card => {
    card.style.display = card.dataset.search.includes(query) ? "" : "none";
  });
}
