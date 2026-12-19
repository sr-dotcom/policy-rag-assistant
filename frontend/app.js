/**
 * UNC Charlotte Academic Policy Assistant — frontend logic
 *
 * Single state object + DOM mutation functions.
 * SSE streaming via fetch + ReadableStream (POST body required).
 * Markdown: marked.js (throttled 100ms) → DOMPurify.sanitize() → innerHTML.
 *
 * Security: All user-provided text is escaped via escapeHtml() before DOM
 * insertion. Markdown output is sanitized through DOMPurify.sanitize().
 * SVG icons are hardcoded constants, not user-derived.
 */

'use strict';

/* ─────────────────────────────────────────────────────────────
   Legal banner — sessionStorage dismissal
   ───────────────────────────────────────────────────────────── */

function legalBannerDismiss() {
  var banner = document.getElementById('legal-banner');
  if (banner) { banner.hidden = true; }
  try { sessionStorage.setItem('legal-banner-dismissed', '1'); } catch (_) {}
}

(function () {
  try {
    if (sessionStorage.getItem('legal-banner-dismissed') === '1') {
      var banner = document.getElementById('legal-banner');
      if (banner) { banner.hidden = true; }
    }
  } catch (_) {}
})();

/* ─────────────────────────────────────────────────────────────
   State
   ───────────────────────────────────────────────────────────── */

const state = {
  mode: 'official',
  audience: null,
  conversationHistory: [],
  uploadSessionId: null,
  uploadFilename: null,
  isStreaming: false,
  currentRequestId: null,
  answerCount: 0,
};

// Citation metadata keyed by 1-based index — populated by buildCitationHtml(),
// consumed by the hover-popover event delegation.
var _citationDataMap = new Map();

/* ─────────────────────────────────────────────────────────────
   Typeahead Query Map
   ───────────────────────────────────────────────────────────── */

const TYPEAHEAD_MAP = [
  // Grading / GPA
  { query: 'gpa',              question: 'What is the minimum GPA required to remain in good standing?' },
  { query: 'grade',            question: 'How is my GPA calculated at UNC Charlotte?' },
  { query: 'incomplete grade', question: 'How do I request an incomplete grade?' },
  { query: 'grade appeal',     question: 'How do I appeal a final grade?' },
  { query: 'pass fail',        question: 'Can I take a course pass/fail and how does it affect my GPA?' },
  { query: 'academic probation', question: 'What are the requirements to be removed from academic probation?' },

  // Graduation
  { query: 'graduation',       question: 'What are the requirements to graduate with honors?' },
  { query: 'graduate',         question: 'When is the deadline to apply for graduation?' },
  { query: 'commencement',     question: 'What are the commencement ceremony details?' },
  { query: 'degree audit',     question: 'How do I check my degree audit and remaining requirements?' },
  { query: 'transfer credit',  question: 'How are transfer credits counted toward graduation?' },

  // Registration
  { query: 'register',         question: 'How do I register for classes?' },
  { query: 'add drop',         question: 'What is the last day to add or drop a course?' },
  { query: 'withdraw',         question: 'What is the process for withdrawing from a course?' },
  { query: 'overload',         question: 'How do I get permission to take more than 18 credit hours?' },
  { query: 'waitlist',         question: 'How does the course waitlist work?' },
  { query: 'repeat course',    question: 'What is the policy for repeating a course?' },

  // Majors / Programs
  { query: 'major',            question: 'How do I declare or change my major?' },
  { query: 'minor',            question: 'How do I add a minor to my degree plan?' },
  { query: 'double major',     question: 'What are the requirements for a double major?' },
  { query: 'transfer',         question: 'What is the process for transferring to a different program?' },

  // Academic Integrity / Appeals
  { query: 'academic integrity', question: 'What are the penalties for academic dishonesty?' },
  { query: 'honor code',       question: 'What is covered under the UNC Charlotte honor code?' },
  { query: 'appeal',           question: 'How do I file an academic appeal?' },
  { query: 'plagiarism',       question: 'What is the policy on plagiarism?' },

  // Calendar / Deadlines
  { query: 'deadline',         question: 'Where can I find important academic deadlines?' },
  { query: 'academic calendar', question: 'What are the key dates in the academic calendar?' },
  { query: 'final exam',       question: 'When is the final exam period?' },
  { query: 'spring break',     question: 'When is spring break?' },

  // Graduate Policies
  { query: 'graduate policy',  question: 'What is the maximum number of credit hours for a graduate degree?' },
  { query: 'dissertation',     question: 'What are the dissertation submission requirements?' },
  { query: 'thesis',           question: 'What is the process for submitting a thesis?' },
  { query: 'graduate standing', question: 'What GPA is required to maintain good standing in a graduate program?' },
];

/* ─────────────────────────────────────────────────────────────
   SVG Constants (no emoji anywhere — all hardcoded, not user-derived)
   ───────────────────────────────────────────────────────────── */

const AVATAR_SVG_32 = '<svg viewBox="0 0 32 32" width="32" height="32" aria-hidden="true" focusable="false"><circle cx="16" cy="16" r="16" class="msg-avatar-circle"/><text x="50%" y="50%" dominant-baseline="central" text-anchor="middle" font-family="Inter,system-ui,-apple-system,sans-serif" font-size="15" font-weight="700" class="msg-avatar-text">P</text></svg>';

const CHEVRON_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="6 9 12 15 18 9"></polyline></svg>';

const DOC_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>';

const THUMBS_UP_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3"/></svg>';

const THUMBS_DOWN_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3zm7-13h2.67A2.31 2.31 0 0 1 22 4v7a2.31 2.31 0 0 1-2.33 2H17"/></svg>';

const GLOBE_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>';

const CLIPBOARD_SVG = '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="1" width="8" height="11" rx="1"/><path d="M5 4H3a1 1 0 0 0-1 1v9a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1v-2"/></svg>';

const PRINTER_SVG = '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 6V2h8v4"/><rect x="1" y="6" width="14" height="7" rx="1"/><path d="M4 10h8M4 13h8"/><rect x="4" y="10" width="8" height="5" rx="0"/></svg>';

const SEARCH_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>';

var POLICY_TYPE_LABELS = {
  grading: 'Grading Policy',
  enrollment: 'Enrollment & Registration',
  standing: 'Academic Standing',
  graduation: 'Graduation Requirements',
  conduct: 'Academic Conduct',
  transfer: 'Transfer Credit',
  calendar: 'Academic Calendar'
};

/* ─────────────────────────────────────────────────────────────
   DOM refs
   ───────────────────────────────────────────────────────────── */

let $main, $messages, $emptyState, $input, $sendBtn, $uploadPanel,
    $fileInput, $clearBtn, $scrollPill;

/* ─────────────────────────────────────────────────────────────
   Security helpers — used for ALL user-provided content
   ───────────────────────────────────────────────────────────── */

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function escapeAttr(str) {
  if (!str) return '';
  return String(str).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

/* ─────────────────────────────────────────────────────────────
   Citation HTML builder
   ───────────────────────────────────────────────────────────── */

/**
 * Replace bracket citations like [Title — Section — Anchor] in sanitized HTML
 * with numbered <sup> superscripts. Populates _citationDataMap for popover lookup.
 *
 * Called only from finalizeAnswer() — never during streaming.
 */
function buildCitationHtml(html, citations) {
  _citationDataMap.clear();

  if (!citations || citations.length === 0) return html;

  // Build a lookup map: bracket interior string → {idx, cit}
  var citByKey = new Map();
  citations.forEach(function(cit, i) {
    var key = cit.citation;
    if (key) citByKey.set(key, { idx: i + 1, cit: cit });
  });

  // Replace all bracket-citation patterns in the HTML string
  // Pattern: [text — text] or [text — text — text] (em-dash U+2014)
  var result = html.replace(/\[([^\]]+\u2014[^\]]+(?:\u2014[^\]]*)*)\]/g, function(match, interior) {
    var entry = citByKey.get(interior);

    // Fallback: prefix match on source_title (handles 2-segment citations)
    if (!entry) {
      citByKey.forEach(function(val) {
        if (!entry && val.cit.source_title && interior.startsWith(val.cit.source_title)) {
          entry = val;
        }
      });
    }

    if (!entry) return match; // graceful fallback — leave bracket as-is

    var idx = entry.idx;
    _citationDataMap.set(idx, entry.cit);
    return '<sup class="cit-ref" data-idx="' + escapeAttr(String(idx)) +
      '" tabindex="0" aria-label="Source ' + escapeAttr(String(idx)) + '">' + idx + '</sup>';
  });

  return result;
}

/* ─────────────────────────────────────────────────────────────
   Safe DOM helpers
   ───────────────────────────────────────────────────────────── */

/**
 * Create an element with safe text content and optional attributes.
 * Never uses innerHTML for user-provided data.
 */
function createEl(tag, className, textContent) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (textContent) el.textContent = textContent;
  return el;
}

/**
 * Set trusted HTML on an element. Only used for:
 * 1. Hardcoded SVG icon constants (not user-derived)
 * 2. DOMPurify.sanitize(marked.parse(...)) output
 * The name makes the security audit trail explicit.
 */
function setTrustedHTML(el, html) {
  el.innerHTML = html;  // eslint-disable-line no-unsanitized/property
}

/* ─────────────────────────────────────────────────────────────
   Utilities
   ───────────────────────────────────────────────────────────── */

function newRequestId() {
  return Math.random().toString(36).slice(2, 10);
}

function scrollToBottom() {
  if ($main) $main.scrollTo({ top: $main.scrollHeight, behavior: 'smooth' });
}

function scrollToBottomInstant() {
  if ($main) $main.scrollTop = $main.scrollHeight;
}

function syncSendButton() {
  const hasContent = $input && $input.value.trim().length > 0;
  const blocked = state.isStreaming;
  if ($sendBtn) {
    $sendBtn.disabled = blocked || !hasContent;
    $sendBtn.setAttribute('aria-disabled', String($sendBtn.disabled));
  }
}

function syncClearButton() {
  if ($clearBtn) {
    $clearBtn.hidden = state.conversationHistory.length === 0 && !$messages.hasChildNodes();
  }
}

function autoResize() {
  if (!$input) return;
  $input.style.height = 'auto';
  $input.style.height = Math.min($input.scrollHeight, 120) + 'px';
}

/**
 * Map chunk distances to confidence level.
 * BM25-only sentinels (>= 100) excluded from average.
 */
function distanceToConfidence(distances) {
  if (!distances || distances.length === 0) return 'good';
  const real = distances.filter(function(d) { return d < 100; });
  const sample = real.length > 0 ? real : distances;
  const avg = sample.reduce(function(a, b) { return a + b; }, 0) / sample.length;
  if (avg < 0.85) return 'high';
  if (avg < 1.05) return 'good';
  return 'low';
}

/* ─────────────────────────────────────────────────────────────
   Empty State
   ───────────────────────────────────────────────────────────── */

function hideEmptyState() {
  if (!$emptyState || $emptyState.style.display === 'none') return;
  $emptyState.classList.add('fade-out');
  setTimeout(function() {
    $emptyState.style.display = 'none';
    $emptyState.classList.remove('fade-out');
  }, 150);
}

function showEmptyState() {
  if (!$emptyState) return;
  $emptyState.style.display = '';
}

/* ─────────────────────────────────────────────────────────────
   Message Rendering — User
   ───────────────────────────────────────────────────────────── */

function appendUserMessage(text) {
  hideEmptyState();
  var wrap = createEl('div', 'msg-user msg-appear');
  var bubble = createEl('div', 'msg-user-bubble');
  bubble.textContent = text;
  wrap.appendChild(bubble);
  $messages.appendChild(wrap);
  scrollToBottom();
  syncClearButton();
  return wrap;
}

/* ─────────────────────────────────────────────────────────────
   Answer Body Transforms — Timeline / Step Indicator (S04)
   ───────────────────────────────────────────────────────────── */

var PROCESS_VERB_RE = /submit|complet|contact|obtain|request|schedul|provid|fil[ei]|meet|visit|drop|add|log in|sign|pay|receiv|approv/i;
var REQUIREMENT_RE  = /\d+\.\d+.*gpa|credit hour|minimum grade/i;

function preprocessMarkdown(text) {
  // Strip GFM task-list syntax before marked parses it — prevents interactive checkboxes
  return text.replace(/^(\s*[-*+])\s+\[[ xX]\]\s+/gm, '$1 ');
}

function detectTimeline(ol) {
  var items = ol.querySelectorAll(':scope > li');
  if (items.length < 3) return false;
  var total = items.length;
  var processHits = 0;
  var reqHits = 0;
  items.forEach(function(li) {
    var text = li.textContent || '';
    if (PROCESS_VERB_RE.test(text)) processHits++;
    if (REQUIREMENT_RE.test(text))  reqHits++;
  });
  if (reqHits / total >= 0.5) return false;
  return (processHits / total) >= 0.4;
}

function renderStepIndicator(ol) {
  var items = ol.querySelectorAll(':scope > li');
  var container = document.createElement('div');
  container.className = 'step-indicator';
  var idx = 0;
  items.forEach(function(li) {
    idx++;
    var stepItem = document.createElement('div');
    stepItem.className = 'step-item';

    var numSpan = document.createElement('span');
    numSpan.className = 'step-number';
    numSpan.textContent = String(idx);

    var textSpan = document.createElement('span');
    textSpan.className = 'step-text';
    Array.from(li.childNodes).forEach(function(node) {
      textSpan.appendChild(node.cloneNode(true));
    });

    stepItem.appendChild(numSpan);
    stepItem.appendChild(textSpan);
    container.appendChild(stepItem);
  });
  ol.parentNode.replaceChild(container, ol);
}

function transformAnswerBody(answerEl, answerId) {
  if (!answerEl) return;
  answerEl.querySelectorAll('ol').forEach(function(ol) {
    if (detectTimeline(ol)) {
      renderStepIndicator(ol);
    }
  });
}

/* ─────────────────────────────────────────────────────────────
   Message Rendering — Assistant Bubble API
   ───────────────────────────────────────────────────────────── */

function createAssistantBubble(mode) {
  hideEmptyState();

  var row = createEl('div', 'msg-assistant msg-appear');
  var avatar = createEl('div', 'msg-assistant-avatar');
  avatar.setAttribute('aria-hidden', 'true');
  setTrustedHTML(avatar, AVATAR_SVG_32);  // hardcoded SVG constant

  var card = createEl('div', 'msg-assistant-card');
  if (mode === 'upload') {
    card.dataset.mode = 'upload';
    var uploadBadge = createEl('span', 'upload-mode-badge', 'Uploaded PDF');
    card.appendChild(uploadBadge);
  }

  // Typing dots indicator (shown while waiting for first token)
  var typing = createEl('div', 'typing-dots');
  typing.appendChild(createEl('span', 'typing-dot'));
  typing.appendChild(createEl('span', 'typing-dot'));
  typing.appendChild(createEl('span', 'typing-dot'));
  card.appendChild(typing);

  row.appendChild(avatar);
  row.appendChild(card);
  $messages.appendChild(row);
  scrollToBottom();
  syncClearButton();

  // Internal state
  var rawTokens = '';
  var renderTimer = null;
  var answerEl = null;

  function setStreaming() {
    typing.remove();
    answerEl = createEl('div', 'answer-body streaming-cursor');
    card.appendChild(answerEl);
  }

  function scheduleRender() {
    if (renderTimer) return;
    renderTimer = setTimeout(function() {
      renderTimer = null;
      if (answerEl && rawTokens) {
        // DOMPurify sanitizes marked output — safe innerHTML
        setTrustedHTML(answerEl, DOMPurify.sanitize(marked.parse(preprocessMarkdown(rawTokens))));
        scrollToBottomInstant();
      }
    }, 100);
  }

  function appendToken(text) {
    rawTokens += text;
    scheduleRender();
  }

  function finalizeAnswer(fullText, citations) {
    if (renderTimer) { clearTimeout(renderTimer); renderTimer = null; }
    typing.remove();
    if (!answerEl) {
      answerEl = createEl('div', 'answer-body');
      card.appendChild(answerEl);
    }
    var content = fullText || rawTokens;
    if (answerEl) {
      answerEl.classList.remove('streaming-cursor');
      // DOMPurify sanitizes marked output — safe innerHTML
      var sanitized = content ? DOMPurify.sanitize(marked.parse(preprocessMarkdown(content))) : '';
      // Inject superscript citation refs after sanitization (not user-derived)
      if (citations && citations.length > 0) {
        sanitized = buildCitationHtml(sanitized, citations);
      }
      setTrustedHTML(answerEl, sanitized);
    }
    if (mode === 'upload') {
      var disc = createEl('p', 'upload-mode-disclaimer', 'Answers from uploaded PDF only — verify against official UNC Charlotte sources.');
      card.appendChild(disc);
    }
    scrollToBottom();
    transformAnswerBody(answerEl, state.answerCount);
  }

  /** Source chips — shown during streaming (on meta event) */
  function showSourceChips(citations) {
    if (!citations || citations.length === 0) return;

    var seen = new Set();
    var unique = citations.filter(function(c) {
      var key = c.source_title || c.filename || 'Document';
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });

    var visible = unique.slice(0, 5);
    var overflow = unique.length - 5;

    var chipsEl = createEl('div', 'source-chips');

    visible.forEach(function(item) {
      var label = item.source_type === 'user_upload'
        ? (item.filename || 'Uploaded PDF')
        : (item.source_title || 'Policy document');
      var display = label;

      var href = item.official_url && item.official_url.trim()
        ? item.official_url + (item.page_or_anchor || '')
        : '';

      var chip;
      if (href) {
        chip = document.createElement('a');
        chip.className = 'source-chip';
        chip.href = href;
        chip.target = '_blank';
        chip.rel = 'noopener noreferrer';
      } else {
        chip = createEl('span', 'source-chip');
      }
      chip.title = label;
      var dot = createEl('span', 'source-chip-dot');
      chip.appendChild(dot);
      chip.appendChild(document.createTextNode(' ' + display));
      chipsEl.appendChild(chip);
    });

    if (overflow > 0) {
      var more = createEl('span', 'source-chips-overflow', '+' + overflow + ' more');
      chipsEl.appendChild(more);
    }

    if (answerEl) {
      card.insertBefore(chipsEl, answerEl);
    } else {
      card.appendChild(chipsEl);
    }
    scrollToBottom();
  }

  /** Apply colored left border to card based on confidence level */
  function applyConfidenceBorder(level) {
    card.classList.remove('conf-border-high', 'conf-border-good', 'conf-border-low');
    if (level === 'high' || level === 'good' || level === 'low') {
      card.classList.add('conf-border-' + level);
    }
  }

  /** Sources expander — always starts collapsed */
  function showSources(citations, retrievalMeta, serverConf) {
    var level = serverConf || (retrievalMeta
      ? distanceToConfidence(retrievalMeta.chunk_distances)
      : 'good');

    applyConfidenceBorder(level);

    if (!citations || citations.length === 0) return;

    var expander = createEl('div', 'sources-expander');

    var toggle = document.createElement('button');
    toggle.className = 'sources-toggle';
    toggle.setAttribute('aria-expanded', 'false');
    toggle.setAttribute('aria-label', 'View ' + citations.length + ' source details');

    var toggleLeft = createEl('span', 'sources-toggle-left');
    setTrustedHTML(toggleLeft, DOC_SVG);  // hardcoded SVG constant
    toggleLeft.appendChild(document.createTextNode(' View source details'));

    var chevron = createEl('span', 'sources-chevron');
    setTrustedHTML(chevron, CHEVRON_SVG);  // hardcoded SVG constant

    toggle.appendChild(toggleLeft);
    toggle.appendChild(chevron);

    var content = createEl('div', 'sources-content');
    var cardsWrap = createEl('div', 'sources-cards');

    function buildCitCard(cit) {
      var citCard = createEl('div', 'citation-card');
      var isUpload = cit.source_type === 'user_upload';

      if (isUpload) {
        var fname = cit.filename || cit.section || 'uploaded.pdf';
        var page = cit.page_or_anchor ? ' \u2014 ' + cit.page_or_anchor : '';
        var titleEl = createEl('div', 'citation-title', fname + page);
        citCard.appendChild(titleEl);
      } else {
        var hasUrl = cit.official_url && cit.official_url.trim();
        if (hasUrl) {
          var titleLink = document.createElement('a');
          titleLink.className = 'citation-title';
          titleLink.href = cit.official_url;
          titleLink.target = '_blank';
          titleLink.rel = 'noopener noreferrer';
          titleLink.textContent = cit.source_title;
          citCard.appendChild(titleLink);
        } else {
          citCard.appendChild(createEl('div', 'citation-title', cit.source_title));
        }
        var section = [cit.section, cit.page_or_anchor].filter(Boolean).join(' \u2014 ');
        if (section) {
          citCard.appendChild(createEl('div', 'citation-section', section));
        }
      }

      // Excerpt
      var rawText = cit.source_text || '';
      if (rawText.trim()) {
        var excerpt = rawText.length > 300 ? rawText.slice(0, 297) + '\u2026' : rawText;
        var q = createEl('div', 'citation-excerpt', excerpt);
        citCard.appendChild(q);
      }

      // View policy link
      if (!isUpload && cit.official_url && cit.official_url.trim()) {
        var link = document.createElement('a');
        link.className = 'citation-link';
        link.href = cit.official_url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        link.textContent = 'View policy \u2192';
        citCard.appendChild(link);
      }

      return citCard;
    }

    var VISIBLE_CAP = 3;
    var visible = citations.slice(0, VISIBLE_CAP);
    var hidden = citations.slice(VISIBLE_CAP);

    visible.forEach(function(cit) {
      cardsWrap.appendChild(buildCitCard(cit));
    });

    var legend = createEl('div', 'confidence-legend');
    setTrustedHTML(legend,
      'Confidence: ' +
      '<span class="legend-swatch legend-high"></span> high · ' +
      '<span class="legend-swatch legend-good"></span> medium · ' +
      '<span class="legend-swatch legend-low"></span> low');
    content.appendChild(cardsWrap);

    if (hidden.length > 0) {
      var showAllBtn = document.createElement('button');
      showAllBtn.className = 'sources-show-all';
      showAllBtn.textContent = 'Show all ' + citations.length + ' sources';

      var overflowWrap = createEl('div', 'sources-overflow');
      overflowWrap.style.display = 'none';

      hidden.forEach(function(cit) {
        overflowWrap.appendChild(buildCitCard(cit));
      });

      showAllBtn.addEventListener('click', function() {
        overflowWrap.style.display = '';
        showAllBtn.style.display = 'none';
        // Recalculate max-height now that overflow content is visible
        content.style.maxHeight = content.scrollHeight + 'px';
      });

      content.appendChild(showAllBtn);
      content.appendChild(overflowWrap);
    }
    expander.appendChild(toggle);
    expander.appendChild(content);
    card.appendChild(legend);
    card.appendChild(expander);

    toggle.addEventListener('click', function() {
      var isOpen = expander.classList.toggle('open');
      toggle.setAttribute('aria-expanded', String(isOpen));
      if (isOpen) {
        content.style.maxHeight = content.scrollHeight + 'px';
      } else {
        content.style.maxHeight = '0';
      }
    });

    scrollToBottom();
  }

  /** Suggestion chips — auto-submit on click */
  function showSuggestions(suggestions) {
    if (!suggestions || suggestions.length === 0) return;

    var sugEl = createEl('div', 'suggestion-chips');

    suggestions.forEach(function(text) {
      var chip = document.createElement('button');
      chip.className = 'suggestion-chip';
      chip.textContent = text;
      var arrow = createEl('span', 'suggestion-arrow', ' \u2192');
      chip.appendChild(arrow);
      chip.title = text;

      chip.addEventListener('click', function() {
        if (state.isStreaming) return;
        sugEl.style.opacity = '0';
        sugEl.style.transition = 'opacity 150ms ease';
        setTimeout(function() { sugEl.style.display = 'none'; }, 150);
        streamQuestion(text);
      });

      sugEl.appendChild(chip);
    });

    card.appendChild(sugEl);
    scrollToBottom();
  }

  /** Feedback row — sits OUTSIDE the card */
  function showFeedback(requestId) {
    var fbRow = createEl('div', 'feedback-row');
    var label = createEl('span', 'feedback-label', 'Was this helpful?');

    var btnUp = document.createElement('button');
    btnUp.className = 'feedback-btn fb-positive';
    btnUp.setAttribute('aria-label', 'Thumbs up');
    setTrustedHTML(btnUp, THUMBS_UP_SVG);  // hardcoded SVG constant

    var btnDown = document.createElement('button');
    btnDown.className = 'feedback-btn fb-negative';
    btnDown.setAttribute('aria-label', 'Thumbs down');
    setTrustedHTML(btnDown, THUMBS_DOWN_SVG);  // hardcoded SVG constant

    fbRow.appendChild(label);
    fbRow.appendChild(btnUp);
    fbRow.appendChild(btnDown);

    var submitted = false;
    function handleFb(signal, btn) {
      if (submitted) return;
      submitted = true;
      btn.classList.add('selected');
      submitFeedback(requestId, signal);
      fbRow.textContent = '';
      fbRow.appendChild(createEl('span', 'feedback-thanks', 'Thanks!'));
    }

    btnUp.addEventListener('click', function() { handleFb('positive', btnUp); });
    btnDown.addEventListener('click', function() { handleFb('negative', btnDown); });

    row.parentNode.insertBefore(fbRow, row.nextSibling);
    scrollToBottom();
  }

  /** Redirect card for refusals */
  function showRedirectCard(redirect, text) {
    typing.remove();

    var officeName = redirect && redirect.office ? redirect.office : 'the appropriate office';
    var officeUrl = redirect && redirect.url ? redirect.url : null;

    var bodyText = text
      ? text.replace(/^This question is outside the scope of this academic policy assistant\.\s*/i, '')
      : 'This topic is handled by a specialized university office.';

    var topicTitle = 'Outside academic policy scope';
    var forMatch = bodyText.match(/^For\s+(.+?),\s+please/i);
    if (forMatch) {
      topicTitle = 'This question is about ' + forMatch[1];
    }

    var redirectCard = createEl('div', 'redirect-card');

    var titleEl = createEl('div', 'redirect-title', topicTitle);
    redirectCard.appendChild(titleEl);

    // Body: use officeName in the text
    var bodyEl = createEl('div', 'redirect-body');
    bodyEl.textContent = bodyText;
    redirectCard.appendChild(bodyEl);

    // Contact link
    if (officeUrl) {
      var contacts = createEl('div', 'redirect-contacts');
      var link = document.createElement('a');
      link.className = 'redirect-link';
      link.href = officeUrl;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      setTrustedHTML(link, GLOBE_SVG);  // hardcoded SVG constant
      link.appendChild(document.createTextNode(' ' + officeUrl.replace(/^https?:\/\//, '')));
      contacts.appendChild(link);
      redirectCard.appendChild(contacts);
    }

    var actionBtn = document.createElement('button');
    actionBtn.className = 'redirect-action';
    actionBtn.type = 'button';
    actionBtn.textContent = 'Ask about academic policies instead \u2192';
    actionBtn.addEventListener('click', function() {
      if ($input) {
        $input.value = '';
        $input.focus();
        syncSendButton();
      }
    });
    redirectCard.appendChild(actionBtn);

    card.textContent = '';
    card.classList.remove('msg-assistant-card');
    card.appendChild(redirectCard);
    scrollToBottom();
  }

  /** The server gave no answer: say why, and nothing about the documents */
  function showError(text) {
    typing.remove();
    if (answerEl) { answerEl.remove(); answerEl = null; }
    card.appendChild(createEl('p', 'answer-body', text));
    scrollToBottom();
  }

  /** Not-found response — redesigned card with topic chips */
  function showNotFound(suggestedTopics) {
    typing.remove();
    if (answerEl) { answerEl.remove(); answerEl = null; }

    var nfCard = createEl('div', 'not-found-card');

    var head = createEl('div', 'not-found-head');
    var iconSpan = createEl('span', 'not-found-icon');
    setTrustedHTML(iconSpan, SEARCH_SVG);  // hardcoded SVG constant
    var headText = document.createTextNode('No results in official sources');
    head.appendChild(iconSpan);
    head.appendChild(headText);
    nfCard.appendChild(head);

    var desc = createEl('p', 'not-found-desc',
      'This topic wasn’t found in the 21 UNC Charlotte policy documents. Try one of these related areas:');
    nfCard.appendChild(desc);

    var topics = (suggestedTopics && suggestedTopics.length > 0)
      ? suggestedTopics
      : ['Academic Standing', 'Grade Appeals', 'Withdrawal'];

    var chipsRow = createEl('div', 'not-found-chips');
    topics.forEach(function(topic) {
      var chip = document.createElement('button');
      chip.className = 'not-found-chip';
      chip.type = 'button';
      chip.textContent = topic;
      chip.addEventListener('click', function() {
        $input.value = topic;
        $input.dispatchEvent(new Event('input'));
        $input.focus();
      });
      chipsRow.appendChild(chip);
    });
    nfCard.appendChild(chipsRow);

    card.appendChild(nfCard);
    scrollToBottom();
  }

  /** Context bar — related policy area chips */
  function showContextBar(citations) {
    var types = [];
    (citations || []).forEach(function(c) {
      var pt = c.policy_type;
      if (pt && pt !== '' && types.indexOf(pt) === -1) {
        types.push(pt);
      }
    });
    if (types.length < 2) return;

    var bar = createEl('div', 'context-bar');
    var lbl = createEl('span', 'context-bar-label', 'Related areas:');
    bar.appendChild(lbl);

    types.forEach(function(pt) {
      var display = POLICY_TYPE_LABELS[pt] || (pt.charAt(0).toUpperCase() + pt.slice(1));
      var chip = createEl('span', 'context-chip', display);
      bar.appendChild(chip);
    });

    card.appendChild(bar);
    scrollToBottom();
  }

  /** Multi-policy alert banner — shown when answer cites 2+ distinct official policies */
  function showMultiPolicyAlert(citations) {
    var officialCitations = (citations || []).filter(function(c) {
      return c.source_type !== 'user_upload';
    });
    var seen = [];
    officialCitations.forEach(function(c) {
      if (c.source_title && seen.indexOf(c.source_title) === -1) {
        seen.push(c.source_title);
      }
    });
    if (seen.length < 2) return;

    var alertEl = createEl('div', 'multi-policy-alert');
    alertEl.textContent = 'This answer references multiple policies: ' + seen.join(', ') + '.';
    card.insertBefore(alertEl, answerEl);
  }

  /** Copy-to-clipboard button — shown only for answer responses */
  function showCopyButton(text, citations) {
    var btn = document.createElement('button');
    btn.className = 'copy-btn';
    btn.setAttribute('type', 'button');
    btn.setAttribute('aria-label', 'Copy answer to clipboard');
    setTrustedHTML(btn, CLIPBOARD_SVG);  // hardcoded SVG constant
    var labelSpan = createEl('span', 'copy-btn-label', 'Copy');
    btn.appendChild(labelSpan);

    btn.addEventListener('click', function() {
      var copyText = text;
      if (citations && citations.length > 0) {
        copyText += '\n\nSources:\n' + citations.map(function(c) {
          return '- ' + c.source_title + (c.section ? ' > ' + c.section : '');
        }).join('\n');
      }

      function onSuccess() {
        labelSpan.textContent = 'Copied!';
        btn.classList.add('copied');
        setTimeout(function() {
          labelSpan.textContent = 'Copy';
          btn.classList.remove('copied');
        }, 1500);
      }

      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(copyText).then(onSuccess).catch(function() {
          fallbackCopy(copyText, onSuccess);
        });
      } else {
        fallbackCopy(copyText, onSuccess);
      }
    });

    card.appendChild(btn);
    scrollToBottom();
  }

  function fallbackCopy(text, onSuccess) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.top = '-9999px';
    ta.style.left = '-9999px';
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    try {
      document.execCommand('copy');
      onSuccess();
    } catch (e) {
      // silent failure — copy not supported
    }
    document.body.removeChild(ta);
  }

  /** Print button — shown only for answer responses; triggers browser print dialog */
  function showPrintButton() {
    var btn = document.createElement('button');
    btn.className = 'print-btn';
    btn.setAttribute('type', 'button');
    btn.setAttribute('aria-label', 'Print answer');
    setTrustedHTML(btn, PRINTER_SVG);
    var labelSpan = createEl('span', 'print-btn-label', 'Print');
    btn.appendChild(labelSpan);

    btn.addEventListener('click', function() {
      window.print();
    });

    card.appendChild(btn);
  }

  /** "Why this answer?" collapsible explainer — appended after sources */
  function showRetrievalExplainer(explanation) {
    if (!explanation || !explanation.chunks || !explanation.chunks.length) return;

    var details = createEl('details', 'retrieval-explainer');
    var summary = createEl('summary', 'retrieval-explainer-summary', 'Why this answer?');
    details.appendChild(summary);

    var body = createEl('div', 'retrieval-explainer-body');

    var tierLabel = (explanation.confidence_tier || 'unknown').toUpperCase();
    var metaRow = createEl('div', 'retrieval-explainer-meta');

    var querySpan = document.createElement('span');
    querySpan.className = 'retrieval-explainer-query';
    querySpan.textContent = 'Query: ' + escapeHtml(explanation.retrieval_query || '');
    metaRow.appendChild(querySpan);

    var badge = document.createElement('span');
    badge.className = 'retrieval-conf-badge conf-' + (explanation.confidence_tier || 'low');
    badge.textContent = tierLabel;
    metaRow.appendChild(badge);

    body.appendChild(metaRow);

    if (explanation.confidence_reasoning) {
      var reasoning = createEl('p', 'retrieval-explainer-reasoning', explanation.confidence_reasoning);
      body.appendChild(reasoning);
    }

    var table = document.createElement('table');
    table.className = 'retrieval-explainer-table';
    table.setAttribute('role', 'table');
    var thead = document.createElement('thead');
    var headerRow = document.createElement('tr');
    ['Source', 'Section', 'Distance', 'Method'].forEach(function(h) {
      var th = document.createElement('th');
      th.textContent = h;
      headerRow.appendChild(th);
    });
    thead.appendChild(headerRow);
    table.appendChild(thead);

    var tbody = document.createElement('tbody');
    explanation.chunks.forEach(function(ch) {
      var tr = document.createElement('tr');
      var tdSrc = document.createElement('td');
      tdSrc.textContent = ch.source_title || '';
      var tdSec = document.createElement('td');
      tdSec.textContent = ch.section || '';
      var tdDist = document.createElement('td');
      tdDist.className = 'retrieval-explainer-num';
      tdDist.textContent = ch.distance != null ? String(ch.distance) : '—';
      var tdMethod = document.createElement('td');
      tdMethod.className = 'retrieval-explainer-method';
      tdMethod.textContent = ch.method || 'dense';
      tr.appendChild(tdSrc);
      tr.appendChild(tdSec);
      tr.appendChild(tdDist);
      tr.appendChild(tdMethod);
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    body.appendChild(table);
    details.appendChild(body);
    card.appendChild(details);
  }

  return {
    el: row, card: card, setStreaming: setStreaming, appendToken: appendToken,
    finalizeAnswer: finalizeAnswer, showSourceChips: showSourceChips,
    showSources: showSources,
    showContextBar: showContextBar,
    showMultiPolicyAlert: showMultiPolicyAlert,
    showSuggestions: showSuggestions, showFeedback: showFeedback,
    showRedirectCard: showRedirectCard, showNotFound: showNotFound, showError: showError,
    showCopyButton: showCopyButton,
    showPrintButton: showPrintButton,
    showRetrievalExplainer: showRetrievalExplainer,
  };
}

/* ─────────────────────────────────────────────────────────────
   SSE Streaming
   ───────────────────────────────────────────────────────────── */

async function streamQuestion(question) {
  if (state.isStreaming) return;
  if (state.mode === 'upload' && !state.uploadSessionId) {
    showUploadWarning('Please upload a PDF first');
    return;
  }

  var rid = newRequestId();
  state.currentRequestId = rid;
  state.isStreaming = true;
  syncSendButton();
  if ($sendBtn) $sendBtn.classList.add('streaming');

  appendUserMessage(question);

  var requestMode = state.mode;
  var bubble = createAssistantBubble(requestMode);

  var pendingCitations = [];
  var pendingMeta = null;
  var pendingServerConf = null;
  var pendingExplainer = null;
  var streamingStarted = false;

  var reqBody = {
    question: question,
    mode: state.mode,
    conversation_history: state.conversationHistory.map(function(t) {
      return { role: t.role, content: t.content };
    }),
    upload_session_id: state.mode === 'upload' ? state.uploadSessionId : undefined,
    audience: state.audience || undefined,
  };

  var abortCtrl = new AbortController();
  var abortTimer = setTimeout(function() { abortCtrl.abort(); }, 60000);

  try {
    var resp = await fetch('/api/query/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(reqBody),
      signal: abortCtrl.signal,
    });

    if (resp.status === 429) {
      bubble.showError('Rate limit reached \u2014 please wait a moment and try again.');
      return;
    }
    if (!resp.ok) {
      var body = await resp.json().catch(function() { return {}; });
      if (!body.error) throw new Error('HTTP ' + resp.status + ' \u2014 ' + resp.statusText);
      bubble.showError(body.error);  // the upload has expired
      return;
    }

    var reader = resp.body.getReader();
    var decoder = new TextDecoder();
    var buffer = '';
    var fullAnswer = '';
    var responseDone = false;

    while (true) {
      var result = await reader.read();
      if (result.done) break;

      buffer += decoder.decode(result.value, { stream: true });
      var parts = buffer.split('\n\n');
      buffer = parts.pop();

      for (var i = 0; i < parts.length; i++) {
        var part = parts[i];
        if (!part.startsWith('data: ')) continue;
        var chunk;
        try {
          chunk = JSON.parse(part.slice(6));
        } catch (e) {
          continue;
        }

        var type = chunk.type;

        if (type === 'meta') {
          pendingCitations = chunk.citations || [];
          pendingMeta = chunk.retrieval_meta || null;
          pendingServerConf = chunk.confidence || null;
          pendingExplainer = chunk.retrieval_explanation || null;
          // Source chips deferred until "done" — we don't know
          // response_type yet (not_found streams meta then done)

        } else if (type === 'token') {
          if (!streamingStarted) { bubble.setStreaming(); streamingStarted = true; }
          bubble.appendToken(chunk.text || '');
          fullAnswer += chunk.text || '';

        } else if (type === 'done' || (type === 'complete' && chunk.response_type === 'answer')) {
          // "complete" with an answer: the stream broke before the first word and the second try worked
          fullAnswer = chunk.full_answer || chunk.answer || fullAnswer;
          var serverConf = chunk.confidence || pendingServerConf;
          var doneType = chunk.response_type || 'answer';
          var isNotFound = doneType === 'not_found';  // FIX 2
          // For not_found the answer body is in the card — no streaming node needed
          if (!streamingStarted && !isNotFound) {
            bubble.setStreaming();
            streamingStarted = true;
          }
          // FIX 2: suppress source chips/sources on not_found
          if (!isNotFound && doneType === 'answer' && pendingCitations.length > 0) {
            bubble.showMultiPolicyAlert(pendingCitations);
            bubble.showSourceChips(pendingCitations);
          }
          // FIX 1: route not_found to redesigned card instead of finalizeAnswer
          if (isNotFound) {
            bubble.showNotFound(chunk.suggested_topics);
          } else {
            bubble.finalizeAnswer(fullAnswer, doneType === 'answer' ? pendingCitations : []);
          }
          if (!isNotFound && doneType === 'answer') {
            bubble.showSources(pendingCitations, pendingMeta, serverConf);
            bubble.showContextBar(pendingCitations);
            bubble.showRetrievalExplainer(pendingExplainer);
          }
          bubble.showSuggestions(isNotFound ? [] : (chunk.suggestions || []));
          bubble.showFeedback(rid);
          if (!isNotFound && doneType === 'answer') { bubble.showCopyButton(fullAnswer, pendingCitations); bubble.showPrintButton(); }
          state.conversationHistory.push({ role: 'user', content: question });
          state.conversationHistory.push({ role: 'assistant', content: fullAnswer });
          state.answerCount += 1;
          responseDone = true;

        } else if (type === 'complete') {
          handleCompleteEvent(chunk, bubble, question, rid);
          responseDone = true;

        }
        // heartbeat — no action needed
      }
    }

    if (!responseDone) {
      // An "error" event, or a stream that broke off
      if (!fullAnswer) throw new Error('the stream ended without an answer');
      bubble.finalizeAnswer(fullAnswer, pendingCitations);
      bubble.card.appendChild(createEl('p', 'answer-body attachment-error', 'The answer broke off here. Please ask again.'));
    }

  } catch (err) {
    if (err.name === 'AbortError') {
      bubble.showError('Request timed out. Please try again.');
    } else {
      console.error('[ssa] stream error:', err);
      bubble.showError('Something went wrong. Please try again.');
    }
  } finally {
    clearTimeout(abortTimer);
    state.isStreaming = false;
    if ($sendBtn) $sendBtn.classList.remove('streaming');
    syncSendButton();
    syncClearButton();
    scrollToBottom();
  }
}

/* ─────────────────────────────────────────────────────────────
   SSE Event: complete (early-exit paths)
   ───────────────────────────────────────────────────────────── */

function handleCompleteEvent(data, bubble, question, rid) {
  var responseType = data.response_type;
  var answer = data.answer || '';

  if (responseType === 'greeting') {
    bubble.finalizeAnswer(answer);
  } else if (responseType === 'not_found') {
    bubble.showNotFound(data.suggested_topics);
  } else if (responseType === 'refusal') {
    bubble.showRedirectCard(data.redirect || null, answer);
  } else if (responseType === 'input_invalid') {
    bubble.finalizeAnswer(answer);
  } else {
    bubble.finalizeAnswer(answer);
  }

  if (responseType !== 'refusal' && responseType !== 'input_invalid' && responseType !== 'greeting') {
    bubble.showFeedback(rid);
  }

  if (answer && question) {
    state.conversationHistory.push({ role: 'user', content: question });
    state.conversationHistory.push({ role: 'assistant', content: answer });
  }
  syncClearButton();
}

/* ─────────────────────────────────────────────────────────────
   Feedback
   ───────────────────────────────────────────────────────────── */

async function submitFeedback(requestId, signal) {
  try {
    await fetch('/api/feedback', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ request_id: requestId, signal: signal }),
    });
  } catch (err) {
    console.warn('[ssa] feedback failed:', err);
  }
}

/* ─────────────────────────────────────────────────────────────
   Upload Handling
   ───────────────────────────────────────────────────────────── */

async function handleUpload(file) {
  var MAX_MB = 20;
  if (file.size > MAX_MB * 1024 * 1024) {
    showAttachmentStatus('File too large (max ' + MAX_MB + ' MB)', true);
    return;
  }

  showAttachmentStatus('Processing PDF...', false);

  var formData = new FormData();
  formData.append('file', file);

  try {
    var resp = await fetch('/api/upload', {
      method: 'POST',
      body: formData,
    });

    if (!resp.ok) {
      var err = await resp.json().catch(function() { return { detail: 'HTTP ' + resp.status }; });
      showAttachmentStatus('Upload failed: ' + (err.detail || resp.statusText), true);
      return;
    }

    var data = await resp.json();
    state.uploadSessionId = data.upload_session_id;
    state.uploadFilename = data.filename;

    showUploadBadge(data.filename, data.page_count, data.chunk_count);

    if ($uploadPanel) {
      $uploadPanel.classList.remove('panel-open');
      $uploadPanel.setAttribute('aria-hidden', 'true');
    }
  } catch (err2) {
    console.error('[ssa] upload error:', err2);
    showAttachmentStatus('Upload failed \u2014 network error', true);
  }
}

function showAttachmentStatus(text, isError) {
  var $status = document.getElementById('attachment-status');
  if (!$status) return;
  $status.textContent = '';
  var span = createEl('span', isError ? 'attachment-error' : 'attachment-loading', text);
  $status.appendChild(span);
}

function showUploadBadge(filename, pageCount, chunkCount) {
  var $slot = document.getElementById('upload-badge');
  var $status = document.getElementById('attachment-status');
  if ($status) $status.textContent = '';
  if (!$slot) return;

  $slot.textContent = '';

  var badge = createEl('div', 'upload-badge');
  var displayName = filename.length > 20 ? filename.slice(0, 18) + '\u2026' : filename;
  var textSpan = createEl('span', 'upload-badge-text', displayName + ' \u2014 ' + pageCount + 'p \u00b7 ' + chunkCount + 'ch');
  badge.appendChild(textSpan);

  var removeBtn = document.createElement('button');
  removeBtn.className = 'upload-badge-remove';
  removeBtn.setAttribute('aria-label', 'Remove attachment');
  removeBtn.type = 'button';
  removeBtn.textContent = '\u2715';
  removeBtn.addEventListener('click', clearAttachment);
  badge.appendChild(removeBtn);

  $slot.appendChild(badge);
}

function clearAttachment() {
  state.uploadSessionId = null;
  state.uploadFilename = null;

  var $slot = document.getElementById('upload-badge');
  var $status = document.getElementById('attachment-status');
  if ($slot) $slot.textContent = '';
  if ($status) $status.textContent = '';
  if ($fileInput) $fileInput.value = '';

  if (state.mode === 'upload' && $uploadPanel) {
    $uploadPanel.classList.add('panel-open');
    $uploadPanel.setAttribute('aria-hidden', 'false');
  }
}

/* ─────────────────────────────────────────────────────────────
   Mode Toggle
   ───────────────────────────────────────────────────────────── */

function audienceToggle(newAudience) {
  // newAudience is the data-audience value: 'undergraduate', 'auto', 'graduate'
  // state.audience: null for 'auto', otherwise the string value
  state.audience = newAudience === 'auto' ? null : newAudience;
  localStorage.setItem('audienceFilter', newAudience);

  var $audienceToggle = document.getElementById('audience-toggle');
  if ($audienceToggle) {
    $audienceToggle.querySelectorAll('.mode-btn').forEach(function(btn) {
      var isActive = btn.dataset.audience === newAudience;
      btn.classList.toggle('active', isActive);
      btn.setAttribute('aria-pressed', String(isActive));
    });
  }
}

function modeToggle(newMode) {
  if (state.mode === newMode) return;
  state.mode = newMode;

  document.querySelectorAll('.mode-toggle:not(#audience-toggle) .mode-btn').forEach(function(btn) {
    var isActive = btn.dataset.mode === newMode;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-pressed', String(isActive));
  });

  clearAttachment();

  // Hide audience toggle for upload mode — upload collections have no applies_to metadata
  var $audienceToggle = document.getElementById('audience-toggle');
  if ($audienceToggle) {
    $audienceToggle.classList.toggle('hidden', newMode === 'upload');
  }

  if ($uploadPanel) {
    var show = newMode === 'upload';
    $uploadPanel.classList.toggle('panel-open', show);
    $uploadPanel.setAttribute('aria-hidden', String(!show));
  }

  if ($input) {
    $input.placeholder = newMode === 'upload'
      ? 'Ask about your uploaded PDF...'
      : 'Ask about UNC Charlotte academic policies...';
  }
}

/* ─────────────────────────────────────────────────────────────
   Send
   ───────────────────────────────────────────────────────────── */

function handleSend() {
  if (!$input) return;
  var question = $input.value.trim();
  if (!question || state.isStreaming) return;

  if (state.mode === 'upload' && !state.uploadSessionId) {
    showUploadWarning('Please upload a PDF first');
    return;
  }

  $input.value = '';
  autoResize();
  syncSendButton();
  streamQuestion(question);
}

function showUploadWarning(text) {
  var warn = document.getElementById('upload-warning');
  if (!warn) {
    warn = document.createElement('div');
    warn.id = 'upload-warning';
    warn.className = 'upload-warning';
    warn.setAttribute('role', 'alert');
    var wrapper = document.querySelector('.input-wrapper');
    if (wrapper && wrapper.parentNode) {
      wrapper.parentNode.insertBefore(warn, wrapper.nextSibling);
    }
  }
  warn.textContent = text;
  warn.style.display = 'block';
  clearTimeout(warn._timer);
  warn._timer = setTimeout(function() { warn.style.display = 'none'; }, 3000);
}

/* ─────────────────────────────────────────────────────────────
   Clear Conversation
   ───────────────────────────────────────────────────────────── */

function clearConversation() {
  if (state.isStreaming) return;

  $messages.classList.add('fade-out');

  setTimeout(function() {
    state.conversationHistory = [];
    state.answerCount = 0;

    $messages.textContent = '';
    $messages.classList.remove('fade-out');

    showEmptyState();

    if ($input) {
      $input.value = '';
      autoResize();
      $input.focus();
    }
    syncSendButton();
    syncClearButton();
    clearAttachment();
  }, 150);
}

/* ─────────────────────────────────────────────────────────────
   Drag & Drop
   ───────────────────────────────────────────────────────────── */

function bindDragAndDrop(panel) {
  var dropzone = panel.querySelector('.dropzone');
  if (!dropzone) return;

  panel.addEventListener('dragover', function(e) {
    e.preventDefault();
    dropzone.classList.add('drag-over');
  });
  panel.addEventListener('dragleave', function() {
    dropzone.classList.remove('drag-over');
  });
  panel.addEventListener('drop', function(e) {
    e.preventDefault();
    dropzone.classList.remove('drag-over');
    var file = e.dataTransfer && e.dataTransfer.files[0];
    if (file && file.type === 'application/pdf') {
      handleUpload(file);
    } else if (file) {
      showAttachmentStatus('Only PDF files are accepted', true);
    }
  });
}

/* ─────────────────────────────────────────────────────────────
   Scroll-to-latest pill
   ───────────────────────────────────────────────────────────── */

function createScrollPill() {
  $scrollPill = document.createElement('button');
  $scrollPill.className = 'scroll-pill';
  $scrollPill.setAttribute('aria-label', 'Scroll to latest message');

  var arrowSvg = createEl('span');
  setTrustedHTML(arrowSvg, '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="6 9 12 15 18 9"></polyline></svg>');  // hardcoded SVG
  $scrollPill.appendChild(arrowSvg);
  $scrollPill.appendChild(document.createTextNode(' Latest'));

  document.body.appendChild($scrollPill);

  $scrollPill.addEventListener('click', function() {
    scrollToBottom();
    $scrollPill.classList.remove('visible');
  });

  var rafId = null;
  $main.addEventListener('scroll', function() {
    if (rafId) return;
    rafId = requestAnimationFrame(function() {
      rafId = null;
      var dist = $main.scrollHeight - $main.scrollTop - $main.clientHeight;
      $scrollPill.classList.toggle('visible', dist > 200);
    });
  });
}

/* ─────────────────────────────────────────────────────────────
   Typeahead
   ───────────────────────────────────────────────────────────── */

function initTypeahead($typeahead) {
  if (!$input) return;

  var $inputWrapper = document.getElementById('input-wrapper');
  var activeIndex = -1;

  function getItems() {
    return $typeahead.querySelectorAll('.typeahead-item');
  }

  function setActive(idx) {
    var items = getItems();
    items.forEach(function(item, i) {
      item.classList.toggle('active', i === idx);
      if (i === idx) {
        $input.setAttribute('aria-activedescendant', item.id);
      }
    });
    if (idx < 0) $input.removeAttribute('aria-activedescendant');
    activeIndex = idx;
  }

  function hideTypeahead() {
    $typeahead.style.display = 'none';
    $input.setAttribute('aria-expanded', 'false');
    activeIndex = -1;
    $input.removeAttribute('aria-activedescendant');
  }

  function showTypeahead() {
    // Position above the input wrapper using fixed coords
    if ($inputWrapper) {
      var rect = $inputWrapper.getBoundingClientRect();
      $typeahead.style.left   = rect.left + 'px';
      $typeahead.style.width  = rect.width + 'px';
      $typeahead.style.bottom = (window.innerHeight - rect.top + 8) + 'px';
    }
    $typeahead.style.display = 'block';
    $input.setAttribute('aria-expanded', 'true');
  }

  function selectItem(question) {
    if (state.isStreaming) return;
    hideTypeahead();
    $input.value = '';
    autoResize();
    syncSendButton();
    streamQuestion(question);
  }

  function renderMatches(typed) {
    var matches = TYPEAHEAD_MAP.filter(function(entry) {
      return entry.query.includes(typed);
    }).slice(0, 6);

    $typeahead.innerHTML = '';
    activeIndex = -1;
    $input.removeAttribute('aria-activedescendant');

    if (matches.length === 0) {
      hideTypeahead();
      return;
    }

    matches.forEach(function(entry, i) {
      var item = document.createElement('div');
      item.className = 'typeahead-item';
      item.setAttribute('role', 'option');
      item.id = 'typeahead-opt-' + i;
      item.dataset.question = entry.question;
      item.setAttribute('aria-selected', 'false');

      // Bold the matched portion in the question display
      var display = escapeHtml(entry.question);
      var typedEsc = escapeHtml(typed);
      // Case-insensitive highlight in the display text
      var re = new RegExp('(' + typedEsc.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ')', 'gi');
      display = display.replace(re, '<mark>$1</mark>');
      setTrustedHTML(item, display);

      item.addEventListener('mousedown', function(e) {
        // Use mousedown to fire before blur hides the dropdown
        e.preventDefault();
        selectItem(entry.question);
      });
      $typeahead.appendChild(item);
    });

    showTypeahead();
  }

  // Additional input listener — does NOT replace the existing autoResize/syncSendButton listeners
  $input.addEventListener('input', function() {
    var typed = $input.value.trim().toLowerCase();
    if (typed.length < 2) {
      hideTypeahead();
      return;
    }
    renderMatches(typed);
  });

  // Keyboard navigation
  $input.addEventListener('keydown', function(e) {
    if ($typeahead.style.display === 'none' || !$typeahead.style.display) return;

    var items = getItems();
    var count = items.length;

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive(activeIndex < count - 1 ? activeIndex + 1 : 0);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive(activeIndex > 0 ? activeIndex - 1 : count - 1);
    } else if (e.key === 'Enter') {
      if (activeIndex >= 0 && activeIndex < count) {
        e.preventDefault();
        var question = items[activeIndex].dataset.question;
        if (question) selectItem(question);
      }
    } else if (e.key === 'Escape') {
      hideTypeahead();
    }
  });

  // Hide on blur (delayed so mousedown on item fires first)
  $input.addEventListener('blur', function() {
    requestAnimationFrame(function() {
      if (!$typeahead.contains(document.activeElement)) {
        hideTypeahead();
      }
    });
  });

  // Hide on outside click
  document.addEventListener('click', function(e) {
    if (!$typeahead.contains(e.target) && e.target !== $input) {
      hideTypeahead();
    }
  });
}

/* ─────────────────────────────────────────────────────────────
   Topic Card Handlers
   ───────────────────────────────────────────────────────────── */

function bindTopicCards() {
  document.querySelectorAll('.topic-card, .category-pill').forEach(function(card) {
    card.addEventListener('click', function() {
      var question = card.dataset.question;
      if (question && !state.isStreaming) {
        streamQuestion(question);
      }
    });
  });
}

/* ─────────────────────────────────────────────────────────────
   Initialisation
   ───────────────────────────────────────────────────────────── */

document.addEventListener('DOMContentLoaded', function() {
  $main       = document.getElementById('main');
  $messages   = document.getElementById('messages');
  $emptyState = document.getElementById('empty-state');
  $input      = document.getElementById('question-input');
  $sendBtn    = document.getElementById('send-btn');
  $uploadPanel = document.getElementById('upload-panel');
  $fileInput  = document.getElementById('file-input');
  $clearBtn   = document.getElementById('clear-btn');

  // Textarea: auto-resize + Enter=send
  if ($input) {
    $input.addEventListener('input', function() {
      autoResize();
      syncSendButton();
    });
    $input.addEventListener('keydown', function(e) {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        if (!state.isStreaming && $input.value.trim()) handleSend();
      }
    });
  }

  if ($sendBtn) {
    $sendBtn.addEventListener('click', handleSend);
  }

  // Theme toggle
  var $themeBtn = document.getElementById('theme-btn');
  if ($themeBtn) {
    // Sync aria-label with current theme on load
    var _syncThemeLabel = function() {
      var current = document.documentElement.dataset.theme;
      $themeBtn.setAttribute('aria-label',
        current === 'dark' ? 'Switch to light mode' : 'Switch to dark mode');
    };
    _syncThemeLabel();
    $themeBtn.addEventListener('click', function() {
      var current = document.documentElement.dataset.theme;
      var next = current === 'dark' ? 'light' : 'dark';
      document.documentElement.dataset.theme = next;
      localStorage.setItem('theme', next);
      _syncThemeLabel();
    });
  }

  if ($clearBtn) {
    $clearBtn.addEventListener('click', clearConversation);
  }

  document.querySelectorAll('.mode-toggle:not(#audience-toggle) .mode-btn').forEach(function(btn) {
    btn.addEventListener('click', function() { modeToggle(btn.dataset.mode); });
  });

  // Audience toggle handlers
  var $audienceToggle = document.getElementById('audience-toggle');
  if ($audienceToggle) {
    $audienceToggle.querySelectorAll('.mode-btn').forEach(function(btn) {
      btn.addEventListener('click', function() { audienceToggle(btn.dataset.audience); });
    });
    // Restore from localStorage
    var storedAudience = localStorage.getItem('audienceFilter');
    if (storedAudience === 'undergraduate' || storedAudience === 'graduate' || storedAudience === 'auto') {
      audienceToggle(storedAudience);
    }
  }

  bindTopicCards();

  if ($fileInput) {
    $fileInput.addEventListener('change', function() {
      var file = $fileInput.files[0];
      $fileInput.value = '';  // else choosing the same file again does nothing
      if (file) handleUpload(file);
    });
  }

  if ($uploadPanel) {
    bindDragAndDrop($uploadPanel);
  }

  createScrollPill();

  // Keep --input-area-h in sync so .scroll-pill bottom tracks actual height
  var $inputAreaEl = document.querySelector('.input-area');
  if ($inputAreaEl && typeof ResizeObserver !== 'undefined') {
    new ResizeObserver(function() {
      document.documentElement.style.setProperty('--input-area-h', $inputAreaEl.offsetHeight + 'px');
    }).observe($inputAreaEl);
  }

  // Typeahead singleton — one element reused across all keystrokes
  var $typeahead = document.createElement('div');
  $typeahead.id = 'typeahead-dropdown';
  $typeahead.setAttribute('role', 'listbox');
  $typeahead.setAttribute('aria-label', 'Search suggestions');
  document.body.appendChild($typeahead);
  initTypeahead($typeahead);

  document.addEventListener('keydown', function(e) {
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key === 'N') {
      e.preventDefault();
      clearConversation();
    }
  });

  // ── Citation hover popover ────────────────────────────────
  var $citPopover = document.createElement('div');
  $citPopover.id = 'cit-popover';
  $citPopover.setAttribute('hidden', '');
  $citPopover.innerHTML =
    '<div class="popover-title"></div>' +
    '<div class="popover-section"></div>' +
    '<div class="popover-excerpt"></div>';
  document.body.appendChild($citPopover);

  var _popoverHideTimer = null;

  function showPopover(supEl) {
    var idx = parseInt(supEl.dataset.idx, 10);
    if (!idx) return;
    var cit = _citationDataMap.get(idx);
    if (!cit) return;

    $citPopover.querySelector('.popover-title').textContent = cit.source_title || '';
    $citPopover.querySelector('.popover-section').textContent = cit.section || '';
    $citPopover.querySelector('.popover-excerpt').textContent = cit.source_text || '';

    // Remove hidden so we can measure its height
    $citPopover.removeAttribute('hidden');

    var rect = supEl.getBoundingClientRect();
    var pw = $citPopover.offsetWidth;
    var ph = $citPopover.offsetHeight;

    var top = rect.top - ph - 8;
    if (top < 8) top = rect.bottom + 8; // flip below if not enough room above

    var left = rect.left + rect.width / 2 - pw / 2;
    left = Math.max(8, Math.min(left, window.innerWidth - pw - 8));

    $citPopover.style.top = top + 'px';
    $citPopover.style.left = left + 'px';
  }

  function hidePopover() {
    $citPopover.setAttribute('hidden', '');
  }

  if ($messages) {
    $messages.addEventListener('mouseenter', function(e) {
      if (e.target.classList.contains('cit-ref')) {
        if (_popoverHideTimer) { clearTimeout(_popoverHideTimer); _popoverHideTimer = null; }
        showPopover(e.target);
      }
    }, true);

    $messages.addEventListener('mouseleave', function(e) {
      if (e.target.classList.contains('cit-ref')) {
        _popoverHideTimer = setTimeout(hidePopover, 150);
      }
    }, true);

    $messages.addEventListener('focusin', function(e) {
      if (e.target.classList.contains('cit-ref')) {
        if (_popoverHideTimer) { clearTimeout(_popoverHideTimer); _popoverHideTimer = null; }
        showPopover(e.target);
      }
    });

    $messages.addEventListener('focusout', function(e) {
      if (e.target.classList.contains('cit-ref')) {
        _popoverHideTimer = setTimeout(hidePopover, 150);
      }
    });
  }

  syncSendButton();
  syncClearButton();
});
