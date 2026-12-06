/* NHRS staff portal & pharmacy site - shared behaviour.
 *
 *  <form data-confirm="...">  / <button data-confirm="...">  confirm before submitting
 *  <form data-submit-once>                                  block double submits
 *  <button data-copy="text">                                copy to the clipboard
 *  <button data-print>                                      print the page (receipts)
 *  <form data-checkout>                                     pharmacy bill total / payment preview
 *  .btn, .nav-link, .chip ...                               Material ripple on press
 *  chamber editor rows (data-chamber-toggle / data-chamber-field)
 *  Bootstrap tooltips, auto-dismissing flash messages
 *
 *  LIVE UPDATES (no manual refresh):
 *  <body data-live-version-url="/live/version" data-live-version="N">
 *  <section data-live-region="queue"> ... </section>
 *    Every few seconds the version URL is polled. When the number moves (anyone changed data:
 *    staff, pharmacy or the patient app) the current page is re-fetched in the background and
 *    the inner HTML of every data-live-region is swapped in place. A region is left alone while
 *    the user is typing in it (focused or edited field) and updated on the next change.
 *  <div data-live-region="notif-bell">                    navbar bell; a toast announces new notifications
 *  <form data-live-form>
 *    Submitted with fetch(): the server's response (normally a redirect back to this page) is
 *    used to update the regions and show its flash messages - no page reload. If the server
 *    redirects to a different page, the browser goes there (flash messages are carried over).
 */
(function () {
  "use strict";

  var FLASH_STASH_KEY = "nhrs-carried-flashes";
  var POLL_MS = 4000;
  var HIDDEN_POLL_MS = 20000;

  /* ------------------------------------------------------------------ confirm & submit-once */
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!(form instanceof HTMLFormElement)) {
      return;
    }
    var submitter = event.submitter || null;
    var message = (submitter && submitter.getAttribute("data-confirm")) || form.getAttribute("data-confirm");
    if (message && !window.confirm(message)) {
      event.preventDefault();
      return;
    }
    if (form.hasAttribute("data-submit-once") && !form.hasAttribute("data-live-form")) {
      if (form.getAttribute("data-submitted") === "1") {
        event.preventDefault();
        return;
      }
      form.setAttribute("data-submitted", "1");
      window.setTimeout(function () {
        setButtonsBusy(form, true);
      }, 0);
    }
  });

  function setButtonsBusy(form, busy) {
    form.querySelectorAll('button[type="submit"], input[type="submit"], button:not([type])').forEach(function (button) {
      button.disabled = busy;
      button.classList.toggle("is-submitting", busy);
    });
  }

  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) {
      return;
    }
    document.querySelectorAll("form[data-submit-once]").forEach(function (form) {
      form.removeAttribute("data-submitted");
      setButtonsBusy(form, false);
    });
  });

  /* ------------------------------------------------------------------ copy to clipboard */
  function fallbackCopy(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try {
      document.execCommand("copy");
    } catch (error) {
      /* Clipboard unavailable: nothing else to do. */
    }
    document.body.removeChild(area);
  }
  document.addEventListener("click", function (event) {
    var trigger = event.target.closest ? event.target.closest("[data-copy]") : null;
    if (!trigger) {
      return;
    }
    event.preventDefault();
    var text = trigger.getAttribute("data-copy") || "";
    var markCopied = function () {
      trigger.classList.add("copied");
      window.setTimeout(function () {
        trigger.classList.remove("copied");
      }, 1500);
    };
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(markCopied, function () {
        fallbackCopy(text);
        markCopied();
      });
    } else {
      fallbackCopy(text);
      markCopied();
    }
  });

  /* <button data-history-more> under a past-history timeline: reveal the older entries. */
  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest("[data-history-more]") : null;
    if (!button) {
      return;
    }
    var container = button.parentNode;
    container.querySelectorAll(".history-event.is-extra").forEach(function (item) {
      item.hidden = false;
    });
    button.hidden = true;
  });

  /* ------------------------------------------------------------------ per-region initialisers */
  function syncChamberRow(toggle) {
    var row = toggle.closest(".chamber-row");
    if (!row) {
      return;
    }
    row.classList.toggle("is-off", !toggle.checked);
    row.querySelectorAll("[data-chamber-field]").forEach(function (field) {
      field.disabled = !toggle.checked;
    });
  }
  document.addEventListener("change", function (event) {
    var toggle = event.target;
    if (toggle && toggle.matches && toggle.matches("input[data-chamber-toggle]")) {
      syncChamberRow(toggle);
    }
  });

  function initTooltips(root) {
    if (!(window.bootstrap && window.bootstrap.Tooltip)) {
      return;
    }
    root.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(function (element) {
      window.bootstrap.Tooltip.getOrCreateInstance(element);
    });
  }

  function initFlashAlert(alert) {
    if (alert.getAttribute("data-flash-ready") === "1") {
      return;
    }
    alert.setAttribute("data-flash-ready", "1");
    var autoTimer = null;
    function removeNode() {
      if (alert.parentNode) {
        alert.parentNode.removeChild(alert);
      }
    }
    function dismiss() {
      if (alert.getAttribute("data-dismissing") === "1") {
        return;
      }
      alert.setAttribute("data-dismissing", "1");
      if (autoTimer) {
        window.clearTimeout(autoTimer);
        autoTimer = null;
      }
      alert.classList.add("toast-dismissing");
      var fallback = window.setTimeout(removeNode, 600);
      alert.addEventListener("transitionend", function () {
        window.clearTimeout(fallback);
        removeNode();
      }, { once: true });
    }
    var closeButton = alert.querySelector(".btn-close");
    if (closeButton) {
      closeButton.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();
        dismiss();
      });
    }
    if (!alert.classList.contains("flash-persist")) {  // emergency warnings stay until closed
      autoTimer = window.setTimeout(dismiss, alert.classList.contains("alert-danger") ? 9000 : 5000);
    }
  }

  function initRegion(root) {
    root.querySelectorAll("input[data-chamber-toggle]").forEach(syncChamberRow);
    initTooltips(root);
    root.querySelectorAll(".flash-stack .flash-alert").forEach(initFlashAlert);
    document.dispatchEvent(new CustomEvent("nhrs:region-updated", { detail: { root: root } }));
  }

  /* ------------------------------------------------------------------ flash messages */
  function flashStack() {
    var stack = document.querySelector("main .flash-stack");
    if (!stack) {
      stack = document.createElement("div");
      stack.className = "flash-stack";
      stack.setAttribute("role", "status");
      stack.setAttribute("aria-live", "polite");
      var main = document.querySelector("main");
      if (!main) {
        return null;
      }
      main.insertBefore(stack, main.firstChild);
    }
    return stack;
  }

  function showFlashNodes(nodes) {
    var stack = flashStack();
    if (!stack) {
      return;
    }
    nodes.forEach(function (node) {
      var copy = document.importNode(node, true);
      copy.removeAttribute("data-flash-ready");
      stack.appendChild(copy);
      initFlashAlert(copy);
    });
  }

  function flashesFrom(doc) {
    return Array.prototype.slice.call(doc.querySelectorAll("main .flash-stack .flash-alert"));
  }

  function carryFlashes(doc) {
    try {
      var html = flashesFrom(doc).map(function (node) {
        return node.outerHTML;
      });
      if (html.length) {
        window.sessionStorage.setItem(FLASH_STASH_KEY, JSON.stringify(html));
      }
    } catch (error) {
      /* sessionStorage unavailable: the messages are simply not carried over. */
    }
  }

  function restoreCarriedFlashes() {
    var stored = null;
    try {
      stored = window.sessionStorage.getItem(FLASH_STASH_KEY);
      window.sessionStorage.removeItem(FLASH_STASH_KEY);
    } catch (error) {
      return;
    }
    if (!stored) {
      return;
    }
    var holder = document.createElement("div");
    try {
      holder.innerHTML = JSON.parse(stored).join("");
    } catch (error) {
      return;
    }
    showFlashNodes(Array.prototype.slice.call(holder.querySelectorAll(".flash-alert")));
  }

  /* ------------------------------------------------------------------ live regions */
  function regionName(region) {
    return region.getAttribute("data-live-region");
  }

  function findRegion(doc, name) {
    var all = doc.querySelectorAll("[data-live-region]");
    for (var i = 0; i < all.length; i += 1) {
      if (regionName(all[i]) === name) {
        return all[i];
      }
    }
    return null;
  }

  function isFieldEdited(field) {
    if (field.type === "hidden" || field.disabled) {
      return false;
    }
    if (field.type === "checkbox" || field.type === "radio") {
      return field.checked !== field.defaultChecked;
    }
    if (field.tagName === "SELECT") {
      var hasDefault = false;
      for (var i = 0; i < field.options.length; i += 1) {
        if (field.options[i].defaultSelected) {
          hasDefault = true;
        }
      }
      if (!field.multiple && !hasDefault) {
        /* No option marked selected in the HTML: the browser shows the first enabled one. */
        var firstEnabled = -1;
        for (var k = 0; k < field.options.length; k += 1) {
          if (!field.options[k].disabled) {
            firstEnabled = k;
            break;
          }
        }
        return field.selectedIndex !== firstEnabled && field.selectedIndex !== -1;
      }
      for (var j = 0; j < field.options.length; j += 1) {
        if (field.options[j].selected !== field.options[j].defaultSelected) {
          return true;
        }
      }
      return false;
    }
    return field.value !== field.defaultValue;
  }

  function regionIsBusy(region) {
    var active = document.activeElement;
    if (active && active !== document.body && region.contains(active) && active.matches("input, textarea, select, [contenteditable]")) {
      return true;
    }
    if (region.querySelector("form[data-live-busy]") || region.querySelector(".dropdown-menu.show")) {
      return true;
    }
    var fields = region.querySelectorAll("input, textarea, select");
    for (var i = 0; i < fields.length; i += 1) {
      if (isFieldEdited(fields[i])) {
        return true;
      }
    }
    return false;
  }

  function swapRegions(doc, options) {
    options = options || {};
    var deferred = false;
    document.querySelectorAll("[data-live-region]").forEach(function (region) {
      var fresh = findRegion(doc, regionName(region));
      if (!fresh) {
        return;
      }
      if (fresh.innerHTML === region.innerHTML && fresh.className === region.className) {
        return;
      }
      var forced = options.force && options.force.indexOf(region) !== -1;
      if (!forced && regionIsBusy(region)) {
        deferred = true;
        return;
      }
      var bellBefore = bellState(region);
      var openDetails = [];
      region.querySelectorAll("details[open][id]").forEach(function (details) {
        openDetails.push(details.id);
      });
      var collapseShown = [];
      region.querySelectorAll(".collapse.show[id]").forEach(function (panel) {
        collapseShown.push(panel.id);
      });
      region.className = fresh.className;
      region.innerHTML = fresh.innerHTML;
      openDetails.forEach(function (id) {
        var details = document.getElementById(id);
        if (details && region.contains(details)) {
          details.open = true;
        }
      });
      collapseShown.forEach(function (id) {
        var panel = document.getElementById(id);
        if (panel && region.contains(panel)) {
          panel.classList.add("show");
        }
      });
      region.classList.remove("live-updated");
      void region.offsetWidth; /* restart the highlight animation */
      region.classList.add("live-updated");
      initRegion(region);
      announceNotification(bellBefore, bellState(region));
    });
    var title = doc.querySelector("title");
    if (title && title.textContent) {
      document.title = title.textContent;
    }
    var version = doc.body ? doc.body.getAttribute("data-live-version") : null;
    if (version !== null && version !== "") {
      Live.version = version;
    }
    if (deferred) {
      Live.pending = true;
    }
    return deferred;
  }

  /* ------------------------------------------------------------------ notification bell */
  function bellState(region) {
    var button = region.querySelector(".btn-bell[data-unread]");
    if (!button) {
      return null;
    }
    return {
      unread: parseInt(button.getAttribute("data-unread"), 10) || 0,
      id: button.getAttribute("data-latest-id"),
      title: button.getAttribute("data-latest-title"),
      url: button.getAttribute("data-latest-url")
    };
  }

  /* A toast when the bell gains a new unread notification (text only, never HTML from the server). */
  function announceNotification(before, after) {
    if (!before || !after || !after.id || after.id === before.id || after.unread <= before.unread) {
      return;
    }
    var alert = document.createElement("div");
    alert.className = "alert alert-info flash-alert alert-dismissible fade show";
    alert.setAttribute("role", "alert");
    var icon = document.createElement("i");
    icon.className = "fa-solid fa-bell flash-icon";
    icon.setAttribute("aria-hidden", "true");
    var text = document.createElement("div");
    text.className = "flash-text";
    var link = document.createElement("a");
    link.className = "alert-link notif-toast-link";
    link.href = after.url || "#";
    link.textContent = after.title || "New notification";
    text.appendChild(link);
    var close = document.createElement("button");
    close.type = "button";
    close.className = "btn-close";
    close.setAttribute("aria-label", "Close");
    alert.appendChild(icon);
    alert.appendChild(text);
    alert.appendChild(close);
    showFlashNodes([alert]);
  }

  function parse(html) {
    return new DOMParser().parseFromString(html, "text/html");
  }

  function samePage(url) {
    return url.origin === window.location.origin && url.pathname === window.location.pathname;
  }

  var Live = {
    versionUrl: null,
    version: null,
    pending: false,
    timer: null,
    inFlight: false,

    start: function () {
      var body = document.body;
      this.versionUrl = body.getAttribute("data-live-version-url");
      this.version = body.getAttribute("data-live-version");
      if (!this.versionUrl || !document.querySelector("[data-live-region]")) {
        return;
      }
      var self = this;
      document.addEventListener("visibilitychange", function () {
        if (!document.hidden) {
          self.schedule(50);
        }
      });
      document.addEventListener("focusout", function () {
        if (self.pending) {
          self.schedule(400);
        }
      });
      this.schedule(POLL_MS);
    },

    schedule: function (delay) {
      var self = this;
      window.clearTimeout(this.timer);
      this.timer = window.setTimeout(function () {
        self.tick();
      }, delay);
    },

    tick: function () {
      var self = this;
      if (this.inFlight) {
        this.schedule(POLL_MS);
        return;
      }
      fetch(this.versionUrl, { credentials: "same-origin", cache: "no-store", headers: { Accept: "application/json" } })
        .then(function (response) {
          if (response.status === 401) {
            return null; /* signed out elsewhere: stop polling quietly */
          }
          return response.ok ? response.json() : { v: self.version };
        })
        .then(function (data) {
          if (data === null) {
            return;
          }
          var latest = String(data.v);
          if (latest !== String(self.version) || self.pending) {
            self.pending = false;
            return self.refresh().then(function () {
              self.version = latest;
            });
          }
          return null;
        })
        .catch(function () {
          /* network hiccup: try again on the next tick */
        })
        .then(function () {
          self.schedule(document.hidden ? HIDDEN_POLL_MS : POLL_MS);
        });
    },

    refresh: function () {
      var self = this;
      this.inFlight = true;
      return fetch(window.location.href, { credentials: "same-origin", cache: "no-store", headers: { "X-NHRS-Live": "1" } })
        .then(function (response) {
          var url = new URL(response.url);
          if (!samePage(url)) {
            /* e.g. the session expired and we were sent to the login page */
            window.location.assign(response.url);
            return null;
          }
          return response.text();
        })
        .then(function (html) {
          if (html) {
            var doc = parse(html);
            swapRegions(doc);
            showFlashNodes(flashesFrom(doc));
          }
        })
        .finally(function () {
          self.inFlight = false;
        });
    }
  };

  /* <button data-print> prints the page (pharmacy receipts). */
  document.addEventListener("click", function (event) {
    if (event.target.closest && event.target.closest("[data-print]")) {
      window.print();
    }
  });

  /* ------------------------------------------------------------------ live forms */
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.hasAttribute("data-live-form") || event.defaultPrevented) {
      return;
    }
    if (!window.fetch || !window.FormData || !window.DOMParser) {
      return; /* very old browser: normal submit */
    }
    event.preventDefault();
    if (form.hasAttribute("data-live-busy")) {
      return;
    }
    var data = new FormData(form);
    if (event.submitter && event.submitter.name) {
      data.append(event.submitter.name, event.submitter.value);
    }
    var region = form.closest("[data-live-region]");
    form.setAttribute("data-live-busy", "1");
    setButtonsBusy(form, true);
    Live.inFlight = true;

    /* getAttribute, not form.action: a field named "action" would shadow the property. */
    var target = new URL(form.getAttribute("action") || window.location.href, window.location.href).href;
    fetch(target, {
      method: (form.getAttribute("method") || "POST").toUpperCase(),
      body: data,
      credentials: "same-origin",
      headers: { "X-NHRS-Live": "1" }
    })
      .then(function (response) {
        return response.text().then(function (html) {
          return { response: response, html: html };
        });
      })
      .then(function (result) {
        var url = new URL(result.response.url);
        var doc = parse(result.html);
        if (result.response.redirected && !samePage(url)) {
          carryFlashes(doc);
          window.location.assign(result.response.url);
          return;
        }
        if (result.response.redirected && url.search !== window.location.search) {
          window.history.replaceState(null, "", url.pathname + url.search + window.location.hash);
        }
        var matched = false;
        document.querySelectorAll("[data-live-region]").forEach(function (current) {
          if (findRegion(doc, regionName(current))) {
            matched = true;
          }
        });
        if (!matched && result.response.status >= 400) {
          /* An error page: show it as a message instead of breaking the page. */
          var heading = doc.querySelector("h1");
          var holder = document.createElement("div");
          holder.className = "alert alert-danger flash-alert alert-dismissible fade show";
          holder.setAttribute("role", "alert");
          holder.textContent = (heading ? heading.textContent.trim() + ": " : "") + "the action could not be completed (HTTP " + result.response.status + ").";
          showFlashNodes([holder]);
        }
        var forced = [];
        if (region) {
          forced.push(region);
        }
        if (form.isConnected) {
          form.removeAttribute("data-live-busy");
          setButtonsBusy(form, false);
          form.reset();
        }
        swapRegions(doc, { force: forced });
        showFlashNodes(flashesFrom(doc));
      })
      .catch(function () {
        form.removeAttribute("data-live-busy");
        setButtonsBusy(form, false);
        HTMLFormElement.prototype.submit.call(form); /* network problem with fetch: fall back to a normal submit */
      })
      .finally(function () {
        Live.inFlight = false;
      });
  });

  /* Plain GET filter forms inside the page (search boxes) keep working as normal navigation. */

  /* ------------------------------------------------------------------ Material ripple */
  var RIPPLE_SELECTOR = ".btn, .nhrs-nav-links .nav-link, .category-chip, .doc-chip";
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.addEventListener("pointerdown", function (event) {
    if (reduceMotion || event.button !== 0 || !(event.target instanceof Element)) {
      return;
    }
    var host = event.target.closest(RIPPLE_SELECTOR);
    if (!host || host.disabled || host.classList.contains("disabled")) {
      return;
    }
    var rect = host.getBoundingClientRect();
    var size = Math.max(rect.width, rect.height) * 2;
    var ripple = document.createElement("span");
    ripple.className = "md-ripple";
    ripple.setAttribute("aria-hidden", "true");
    ripple.style.width = ripple.style.height = size + "px";
    ripple.style.left = event.clientX - rect.left - size / 2 + "px";
    ripple.style.top = event.clientY - rect.top - size / 2 + "px";
    host.appendChild(ripple);
    ripple.addEventListener("animationend", function () {
      ripple.remove();
    });
    window.setTimeout(function () {
      ripple.remove();
    }, 1200);
  });

  /* ------------------------------------------------------------------ pharmacy checkout preview
   * <form data-checkout>: [data-subtotal] (paisa) + discount input -> [data-grand-total];
   * the "Paid by" block ([data-payment-method]) hides while "Not paid yet" is selected. */
  function checkoutPaisa(text) {
    var clean = String(text || "").replace(/,/g, "").trim();
    if (!/^\d{1,9}(\.\d{1,2})?$/.test(clean)) {
      return null;
    }
    var parts = clean.split(".");
    return parseInt(parts[0], 10) * 100 + parseInt(((parts[1] || "") + "00").slice(0, 2), 10);
  }
  function checkoutTaka(value) {
    var whole = Math.floor(value / 100).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    return "৳" + whole + "." + ("0" + (value % 100)).slice(-2);
  }
  function syncCheckout(form) {
    if (!form) {
      return;
    }
    var subtotalEl = form.querySelector("[data-subtotal]");
    var grandEl = form.querySelector("[data-grand-total]");
    var discountInput = form.querySelector("[name=discount]");
    if (subtotalEl && grandEl && discountInput) {
      var subtotal = parseInt(subtotalEl.getAttribute("data-subtotal"), 10) || 0;
      var discount = discountInput.value ? checkoutPaisa(discountInput.value) : 0;
      grandEl.textContent = discount === null || discount > subtotal ? "check discount" : checkoutTaka(subtotal - discount);
    }
    var unpaid = form.querySelector("input[name=payment_status][value=unpaid]");
    var method = form.querySelector("[data-payment-method]");
    if (method && unpaid) {
      method.hidden = unpaid.checked;
    }
  }
  ["input", "change"].forEach(function (type) {
    document.addEventListener(type, function (event) {
      if (event.target instanceof Element) {
        syncCheckout(event.target.closest("[data-checkout]"));
      }
    });
  });

  /* ------------------------------------------------------------------ boot */
  initRegion(document);
  restoreCarriedFlashes();
  Live.start();
  window.NHRSLive = Live;
})();
