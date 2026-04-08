/**
 * UNC Charlotte Academic Policy Assistant — frontend logic
 *
 * Architecture: a single `state` object + pure functions that mutate the DOM.
 * SSE streaming via fetch + ReadableStream (native API — POST body required; avoids the GET-only browser built-in).
 * Markdown rendering via marked.js (throttled at 200 ms, final render on done).
 */

'use strict';

/* ─────────────────────────────────────────────────────────────
   Application State
   ───────────────────────────────────────────────────────────── */

const state = {
  mode: 'official',            // 'official' | 'upload'
  conversationHistory: [],     // [{role, content}]
  uploadSessionId: null,
  uploadFilename: null,
  isStreaming: false,
  currentRequestId: null,
  answerCount: 0,              // increments each time a full answer is rendered
  contextIndicatorShown: false, // true once the multi-turn context indicator has been shown
};

/* ── SVG for assistant avatar — N2: replaces 🎓 emoji (renders on all platforms) */
const ASSISTANT_AVATAR_SVG = `<svg viewBox="0 0 32 32" width="32" height="32" aria-hidden="true" focusable="false">
  <rect width="32" height="32" rx="16" fill="#00703C"/>
  <text x="50%" y="50%" dominant-baseline="central" text-anchor="middle"
        font-family="system-ui,-apple-system,sans-serif"
        font-size="15" font-weight="700" fill="white">N</text>
</svg>`;

/* ─────────────────────────────────────────────────────────────
   DOM refs — resolved once after DOMContentLoaded
   ───────────────────────────────────────────────────────────── */

let $messages, $emptyState, $input, $sendBtn, $uploadPanel, $fileInput;
// Note: $attachInfo removed — attachment functions use getElementById directly for the split inline/status pattern

/* ─────────────────────────────────────────────────────────────
   Utilities
   ───────────────────────────────────────────────────────────── */

/** Scroll the chat container to the very bottom. */
function scrollToBottom() {
  const container = document.getElementById('chat-container');
  if (container) container.scrollTop = container.scrollHeight;
}

/** Hide the empty state once the first message arrives. */
function hideEmptyState() {
  if ($emptyState && $emptyState.style.display !== 'none') {
    $emptyState.style.display = 'none';
  }
}

/** Enable / disable the send button based on textarea content. */
function syncSendButton() {
  const hasContent = $input && $input.value.trim().length > 0;
  const blocked = state.isStreaming;
  if ($sendBtn) {
    $sendBtn.disabled = blocked || !hasContent;
    $sendBtn.setAttribute('aria-disabled', String(blocked || !hasContent));
  }
}

/** Auto-resize the textarea up to 140 px. */
function autoResizeTextarea() {
  if (!$input) return;
  $input.style.height = 'auto';
  $input.style.height = Math.min($input.scrollHeight, 140) + 'px';
}

/** Generate a simple random request ID. */
function newRequestId() {
  return Math.random().toString(36).slice(2, 10);
}

/** Turn counter removed from header — context indicator in message stream is sufficient. */
function updateTurnCounter() { /* no-op — replaced by context indicator in stream */ }

/** S2: Inject the multi-turn context indicator once per conversation (after turn 2). */
function maybeShowContextIndicator() {
  const turns = Math.floor(state.conversationHistory.length / 2);
  if (turns < 2 || state.contextIndicatorShown) return;
  state.contextIndicatorShown = true;
  const wrap = document.createElement('div');
  wrap.className = 'context-indicator-wrap';
  wrap.innerHTML = '<span class="context-indicator">↩ Using conversation context</span>';
  $messages.appendChild(wrap);
  scrollToBottom();
}

/**
 * Map the average chunk distance (L2) to a confidence label.
 * Thresholds tuned for hybrid BM25+dense retrieval with RRF re-ranking.
 *
 * With hybrid retrieval the real Chroma L2 distances for correct answers
 * average 0.65–0.80 (vs 0.45–0.65 for dense-only). Thresholds are shifted
 * accordingly so the badge reflects answer quality, not retrieval strategy.
 *
 *   High:   avg < 0.85  (was 0.35 — dense-only calibration)
 *   Good:   avg < 1.05  (was 0.60)
 *   Low:    avg >= 1.05
 *
 * BM25-only chunks arrive with a sentinel distance of 9999.0 (clamped from
 * Python's float('inf') which is invalid JSON).  These are not real L2
 * distances, so we exclude them from the average before applying thresholds.
 * Fallback: if all distances are sentinels, use the full array (rare edge case).
 */
function distanceToConfidence(distances) {
  if (!distances || distances.length === 0) return 'medium';
  // Filter out sentinel / clamped BM25 distances (>= 100 are non-real L2 values)
  const real = distances.filter((d) => d < 100);
  const sample = real.length > 0 ? real : distances;
  const avg = sample.reduce((a, b) => a + b, 0) / sample.length;
  if (avg < 0.85) return 'high';
  if (avg < 1.05) return 'medium';
  return 'low';
}

/* ─────────────────────────────────────────────────────────────
   Empty State Rendering
   ───────────────────────────────────────────────────────────── */

/**
 * Attach click-to-send handlers to all .example-chip buttons.
 * Called once on init; also called whenever new chips are rendered.
 */
function bindExampleChips(container) {
  const chips = (container || document).querySelectorAll('.example-chip');
  chips.forEach((chip) => {
    chip.addEventListener('click', () => {
      // data-question takes precedence over inner text (topic cards use this)
      const text = chip.dataset.question || chip.textContent.trim();
      if (text && !state.isStreaming) {
        $input.value = text;
        syncSendButton();
        handleSend();
      }
    });
  });
}

/* ─────────────────────────────────────────────────────────────
   Message rendering
   ───────────────────────────────────────────────────────────── */

/** Append a user bubble to the message log and return the element. */
function appendUserMessage(text) {
  hideEmptyState();
  const msg = document.createElement('div');
  msg.className = 'message user';
  msg.innerHTML = `
    <div class="message-avatar" aria-hidden="true">U</div>
    <div class="message-body" role="text">${escapeHtml(text)}</div>
  `;
  $messages.appendChild(msg);
  scrollToBottom();
  return msg;
}

/**
 * Create an assistant message bubble placeholder.
 *
 * Returns an API object used by the stream dispatcher:
 *   { el, setStreaming, appendToken, finalizeAnswer,
 *     showSources, showSuggestions, showFeedback, showError }
 */
function createAssistantBubble() {
  hideEmptyState();

  const msg = document.createElement('div');
  msg.className = 'message assistant';

  const body = document.createElement('div');
  body.className = 'message-body';

  // Typing indicator shown while waiting for first token
  const typingEl = document.createElement('div');
  typingEl.className = 'typing-indicator';
  typingEl.innerHTML = `
    <span class="typing-dot"></span>
    <span class="typing-dot"></span>
    <span class="typing-dot"></span>
  `;
  body.appendChild(typingEl);

  // N2: SVG avatar — no emoji rendering issues on any platform
  const avatarEl = document.createElement('div');
  avatarEl.className = 'message-avatar';
  avatarEl.setAttribute('aria-hidden', 'true');
  avatarEl.innerHTML = ASSISTANT_AVATAR_SVG;
  msg.appendChild(avatarEl);
  msg.appendChild(body);
  $messages.appendChild(msg);
  scrollToBottom();

  // Internal state for this bubble
  let rawTokens = '';
  let renderTimer = null;
  let answerContentEl = null;  // the div that holds the rendered markdown

  /** Start streaming: remove typing indicator, show cursor. */
  function setStreaming() {
    typingEl.remove();

    answerContentEl = document.createElement('div');
    answerContentEl.className = 'streaming-cursor';
    body.appendChild(answerContentEl);
  }

  /** Throttled markdown render: runs every 200 ms during streaming. */
  function scheduleRender() {
    if (renderTimer) return;
    renderTimer = setTimeout(() => {
      renderTimer = null;
      if (answerContentEl && rawTokens) {
        answerContentEl.innerHTML = DOMPurify.sanitize(marked.parse(rawTokens));
        scrollToBottom();
      }
    }, 200);
  }

  /** Append a raw text token from the SSE stream. */
  function appendToken(text) {
    rawTokens += text;
    scheduleRender();
  }

  /** Final render when the stream is complete. */
  function finalizeAnswer(fullText) {
    if (renderTimer) {
      clearTimeout(renderTimer);
      renderTimer = null;
    }
    const content = fullText || rawTokens;
    if (answerContentEl) {
      answerContentEl.classList.remove('streaming-cursor');
      answerContentEl.innerHTML = content ? DOMPurify.sanitize(marked.parse(content)) : '';
    }
    scrollToBottom();
  }

  /**
   * Perplexity-style source chips: deduplicated source titles shown above the
   * answer as soon as the meta event arrives.
   * @param {Array} citations  Full citation objects from the meta event
   */
  function showSourceChips(citations) {
    if (!citations || citations.length === 0) return;

    // Deduplicate by source_title (multiple chunks from same source)
    const seen = new Set();
    const unique = citations.filter((c) => {
      const key = c.source_title || c.filename || 'Document';
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    }).slice(0, 5);  // cap at 5 chips

    const DOC_ICON = '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>';

    const row = document.createElement('div');
    row.className = 'source-chips-row';

    unique.forEach(({ source_title, source_type, filename }, i) => {
      const label = source_type === 'user_upload'
        ? (filename || 'Uploaded PDF')
        : source_title || 'Policy document';
      const display = label.length > 26 ? label.slice(0, 24) + '…' : label;

      const chip = document.createElement('span');
      chip.className = 'source-chip';
      chip.style.animationDelay = `${i * 0.06}s`;
      chip.title = label;
      chip.innerHTML = DOMPurify.sanitize(DOC_ICON) + ' ' + escapeHtml(display);
      row.appendChild(chip);
    });

    // Insert above the answer text
    if (answerContentEl) {
      body.insertBefore(row, answerContentEl);
    } else {
      body.appendChild(row);
    }
    scrollToBottom();
  }

  /**
   * Add a human-language confidence line below the answer (before sources toggle).
   * @param {string} level          'high' | 'good' | 'medium' | 'low'
   * @param {number} citationCount  Number of citations (for the count in text)
   * @param {Element} beforeEl      Insert before this element (the sources expander)
   */
  function showConfidenceText(level, citationCount, beforeEl) {
    const el = document.createElement('div');

    let cssLevel, icon, msg;
    const n = citationCount || 0;

    if (level === 'high') {
      cssLevel = 'conf-high';
      icon = '✓';
      msg = `Based on ${n} official UNC Charlotte policy source${n !== 1 ? 's' : ''}`;
    } else if (level === 'good' || level === 'medium') {
      cssLevel = 'conf-medium';
      icon = 'i';
      msg = `Based on ${n} source${n !== 1 ? 's' : ''} — verify important decisions with your academic advisor`;
    } else {
      cssLevel = 'conf-low';
      icon = '!';
      msg = 'Limited information found — contact your academic advisor for authoritative guidance';
    }

    el.className = `confidence-text ${cssLevel}`;
    el.innerHTML = `
      <span class="confidence-text-icon" aria-hidden="true">${escapeHtml(icon)}</span>
      <span class="confidence-text-msg">${escapeHtml(msg)}</span>
    `;

    if (beforeEl && beforeEl.parentNode === body) {
      body.insertBefore(el, beforeEl);
    } else {
      body.appendChild(el);
    }
  }

  /**
   * Render a rich redirect card for out-of-scope refusals.
   * @param {Object|null} redirect  REDIRECT_CATALOG entry: { office, url }
   * @param {string}      text      The pipeline answer text (short summary)
   */
  function showRedirectCard(redirect, text) {
    typingEl.remove();

    const officeName = redirect && redirect.office ? redirect.office : 'the appropriate office';
    const officeUrl  = redirect && redirect.url ? redirect.url : null;

    const card = document.createElement('div');
    card.className = 'redirect-card';

    // Info icon SVG
    const INFO_ICON = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>';

    const headerHtml = `
      <div class="redirect-card-header">
        <div class="redirect-card-icon">${INFO_ICON}</div>
        <span class="redirect-card-title">Outside academic policy scope</span>
      </div>
    `;

    const bodyText = text
      ? text.replace(/^This question is outside the scope of this academic policy assistant\.\s*/i, '')
      : 'This topic is handled by a specialized university office.';

    const bodyHtml = `<div class="redirect-card-body">${escapeHtml(bodyText)}</div>`;

    const officeHtml = officeUrl
      ? `<a class="redirect-card-office" href="${escapeAttr(officeUrl)}" target="_blank" rel="noopener noreferrer">
           <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>
           ${escapeHtml(officeName)}
         </a>`
      : `<span class="redirect-card-office">${escapeHtml(officeName)}</span>`;

    const footerHtml = `
      <div class="redirect-card-footer">
        ${officeHtml}
        <button class="redirect-ask-btn" type="button">Ask about academic policies →</button>
      </div>
    `;

    card.innerHTML = DOMPurify.sanitize(headerHtml + bodyHtml + footerHtml);

    // Wire up the "Ask about academic policies" button
    const askBtn = card.querySelector('.redirect-ask-btn');
    if (askBtn) {
      askBtn.addEventListener('click', () => {
        if ($input) {
          $input.value = '';
          $input.focus();
          syncSendButton();
        }
      });
    }

    body.appendChild(card);
    scrollToBottom();
  }

  /**
   * S1 Phase 1: create the sources expander shell immediately when meta arrives.
   * Shows "N sources" toggle during streaming — no cards yet.
   * Called from handleMetaEvent with the citation count.
   * @param {number} count  Number of citations
   * @returns {HTMLElement}  The expander element (passed to showSourceCards)
   */
  function createSourceShell(count) {
    if (!count) return null;

    // N3: meaningful aria-label on the toggle button
    const toggle = document.createElement('button');
    toggle.className = 'sources-toggle';
    toggle.setAttribute('aria-expanded', 'false');
    toggle.setAttribute(
      'aria-label',
      `${count} source${count !== 1 ? 's' : ''} — click to expand`,
    );
    // SVG document icon replaces 📎 emoji — renders consistently on all platforms
    const SOURCES_ICON = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>';
    const labelSpan = document.createElement('span');
    labelSpan.className = 'sources-icon';
    labelSpan.innerHTML = DOMPurify.sanitize(SOURCES_ICON + ' ' + count + ' source' + (count !== 1 ? 's' : ''));
    const chevSpan = document.createElement('span');
    chevSpan.className = 'sources-chevron';
    chevSpan.setAttribute('aria-hidden', 'true');
    chevSpan.innerHTML = '&#8964;';
    toggle.appendChild(labelSpan);
    toggle.appendChild(chevSpan);

    const sourcesBody = document.createElement('div');
    sourcesBody.className = 'sources-body';
    // Add a loading placeholder while the answer streams
    sourcesBody.innerHTML = '<p style="padding:10px 14px;font-size:12px;color:var(--color-text-muted)">Loading sources…</p>';

    const expander = document.createElement('div');
    expander.className = 'sources-expander';

    toggle.addEventListener('click', () => {
      const isOpen = expander.classList.toggle('open');
      toggle.setAttribute('aria-expanded', String(isOpen));
    });

    expander.appendChild(toggle);
    expander.appendChild(sourcesBody);
    body.appendChild(expander);
    scrollToBottom();

    return { expander, toggle, sourcesBody };
  }

  /**
   * S1 Phase 2 + S4 + S5 + S6:
   * Populate citation cards, update confidence badge, add latency line, open first answer.
   * @param {Array}  citations    Full citation objects from the done event
   * @param {Object} retrievalMeta  Retrieval diagnostics
   * @param {Object} shellRef       Return value of createSourceShell (may be null)
   * @param {string} serverConf     Server-computed confidence ('high'|'good'|'low'|null)
   */
  function showSources(citations, retrievalMeta, shellRef, serverConf) {
    // S4: prefer server-computed confidence; fall back to client-side calculation
    const level = serverConf || (retrievalMeta
      ? distanceToConfidence(retrievalMeta.chunk_distances)
      : 'medium');

    if (!citations || citations.length === 0) {
      if (shellRef) shellRef.expander.remove();
      // Still show confidence text even with no citations (low confidence edge case)
      showConfidenceText(level, 0, null);
      return;
    }

    // Determine which expander to use
    let expander, toggle, sourcesBody;
    if (shellRef) {
      expander = shellRef.expander;
      toggle = shellRef.toggle;
      sourcesBody = shellRef.sourcesBody;
      sourcesBody.innerHTML = '';  // clear loading placeholder
    } else {
      // No shell (early-exit path) — create fresh
      toggle = document.createElement('button');
      toggle.className = 'sources-toggle';
      toggle.setAttribute('aria-expanded', 'false');
      toggle.setAttribute('aria-label', `${citations.length} sources — click to expand`);
      // SVG document icon — same as createSourceShell
      const SOURCES_ICON2 = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>';
      const lbl2 = document.createElement('span');
      lbl2.className = 'sources-icon';
      lbl2.innerHTML = DOMPurify.sanitize(SOURCES_ICON2 + ' ' + citations.length + ' source' + (citations.length !== 1 ? 's' : ''));
      const chev2 = document.createElement('span');
      chev2.className = 'sources-chevron';
      chev2.setAttribute('aria-hidden', 'true');
      chev2.innerHTML = '&#8964;';
      toggle.appendChild(lbl2);
      toggle.appendChild(chev2);
      sourcesBody = document.createElement('div');
      sourcesBody.className = 'sources-body';
      expander = document.createElement('div');
      expander.className = 'sources-expander';
      toggle.addEventListener('click', () => {
        const isOpen = expander.classList.toggle('open');
        toggle.setAttribute('aria-expanded', String(isOpen));
      });
      expander.appendChild(toggle);
      expander.appendChild(sourcesBody);
      body.appendChild(expander);
    }

    // Populate citation cards
    citations.forEach((cit) => {
      const card = document.createElement('div');
      card.className = 'citation-card';

      const isUpload = cit.source_type === 'user_upload';

      // Header row: title + section/page
      const header = document.createElement('div');
      header.className = 'citation-card-header';

      if (isUpload) {
        const filename = cit.filename || cit.section || 'uploaded.pdf';
        const page = cit.page_or_anchor ? ` — ${cit.page_or_anchor}` : '';
        header.innerHTML = `
          <span class="citation-source">📄 ${escapeHtml(filename)}${escapeHtml(page)}</span>
        `;
      } else {
        const hasUrl = cit.official_url && cit.official_url.trim() !== '';
        const titleHtml = hasUrl
          ? `<a class="citation-link" href="${escapeAttr(cit.official_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(cit.source_title)}</a>`
          : `<span class="citation-source">${escapeHtml(cit.source_title)}</span>`;
        const sectionText = [cit.section, cit.page_or_anchor].filter(Boolean).join(' — ');
        header.innerHTML = `
          ${titleHtml}
          ${sectionText ? `<span class="citation-section">${escapeHtml(sectionText)}</span>` : ''}
        `;
      }
      card.appendChild(header);

      // Source text excerpt (first 300 chars)
      const rawText = cit.source_text || '';
      if (rawText.trim()) {
        const excerpt = rawText.length > 300 ? rawText.slice(0, 297) + '…' : rawText;
        const quote = document.createElement('blockquote');
        quote.className = 'citation-source-text';
        quote.textContent = excerpt;
        card.appendChild(quote);
      }

      // 'View policy →' link (official sources only)
      if (!isUpload && cit.official_url && cit.official_url.trim() !== '') {
        const linkRow = document.createElement('div');
        linkRow.className = 'citation-link-row';
        linkRow.innerHTML = `<a class="citation-link view-link" href="${escapeAttr(cit.official_url)}" target="_blank" rel="noopener noreferrer">View policy</a>`;
        card.appendChild(linkRow);
      }

      sourcesBody.appendChild(card);
    });

    // Sources always start collapsed — never auto-expand.
    // On the first answer, a brief pulse ring draws attention to the toggle.
    const isFirst = state.answerCount === 0;
    state.answerCount += 1;
    if (isFirst) {
      expander.classList.add('sources-pulse');
      // Remove the animation class after it completes so it can re-trigger if needed
      expander.addEventListener('animationend', () => {
        expander.classList.remove('sources-pulse');
      }, { once: true });
    }

    // Human-language confidence text — inserted BEFORE sources expander
    showConfidenceText(level, citations.length, expander);

    scrollToBottom();
  }

  /** Render follow-up suggestion chips below the answer. */
  function showSuggestions(suggestions) {
    if (!suggestions || suggestions.length === 0) return;

    const row = document.createElement('div');
    row.className = 'suggestion-chips';
    row.setAttribute('aria-label', 'Follow-up suggestions');

    suggestions.forEach((text) => {
      const chip = document.createElement('button');
      chip.className = 'suggestion-chip';
      // Truncate display text to 80 chars; keep full text in title tooltip
      const display = text.length > 80 ? text.slice(0, 77) + '…' : text;
      chip.textContent = display + ' →';
      chip.title = text;
      chip.addEventListener('click', () => {
        if (!state.isStreaming) {
          // Auto-submit: hide suggestions and send immediately
          row.style.display = 'none';
          $input.value = '';
          syncSendButton();
          streamQuestion(text);
        }
      });
      row.appendChild(chip);
    });

    body.appendChild(row);
    scrollToBottom();
  }

  /** Render thumbs-up / thumbs-down feedback row. */
  function showFeedback(requestId) {
    const row = document.createElement('div');
    row.className = 'feedback-row';
    row.innerHTML = `
      <span class="feedback-label">Was this helpful?</span>
      <button class="feedback-btn" data-signal="positive" aria-label="Thumbs up — helpful">👍</button>
      <button class="feedback-btn" data-signal="negative" aria-label="Thumbs down — not helpful">👎</button>
    `;

    let submitted = false;

    row.querySelectorAll('.feedback-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (submitted) return;          // prevent double-submit
        submitted = true;

        const signal = btn.dataset.signal;
        submitFeedback(requestId, signal);

        // Replace buttons with a thanks confirmation
        row.innerHTML = `<span class="feedback-thanks">Thanks! ✓</span>`;
      });
    });

    body.appendChild(row);
    scrollToBottom();
  }

  /**
   * Replace the bubble content with an error or status message.
   * @param {string} responseType  'not_found' | 'refusal' | 'error'
   * @param {string} text          Message text
   */
  function showError(responseType, text) {
    typingEl.remove();
    if (confidenceBadgeEl) confidenceBadgeEl.remove();
    if (answerContentEl) answerContentEl.remove();

    const cssClass = responseType === 'refusal' ? 'refusal-msg' : 'not-found-msg';
    const icon = responseType === 'refusal' ? 'ℹ️' : '🔍';

    const el = document.createElement('div');
    el.className = cssClass;
    el.innerHTML = `
      <span class="status-icon" aria-hidden="true">${icon}</span>
      <span>${escapeHtml(text)}</span>
    `;
    body.appendChild(el);
    scrollToBottom();
  }

  return { el: msg, setStreaming, appendToken, finalizeAnswer, showSourceChips, createSourceShell, showSources, showSuggestions, showFeedback, showError, showRedirectCard };
}

/* ─────────────────────────────────────────────────────────────
   SSE Streaming
   ───────────────────────────────────────────────────────────── */

/**
 * POST /api/query/stream and drive the assistant bubble via SSE chunks.
 * Uses fetch + ReadableStream so a POST body can be sent.
 */
async function streamQuestion(question) {
  if (state.isStreaming) return;

  const rid = newRequestId();
  state.currentRequestId = rid;
  state.isStreaming = true;
  syncSendButton();
  if ($sendBtn) $sendBtn.classList.add('streaming');

  appendUserMessage(question);
  maybeShowContextIndicator();

  const bubble = createAssistantBubble();
  bubble.setStreaming();

  // S1: track the source shell created on meta event
  let sourceShell = null;
  // Capture citations and server confidence for the done handler
  let pendingCitations = [];
  let pendingMeta = null;
  let pendingServerConf = null;
  // (latency tracking removed — not surfaced in UI)

  const body = {
    question,
    mode: state.mode,
    conversation_history: state.conversationHistory.map((t) => ({
      role: t.role,
      content: t.content,
    })),
    upload_session_id: state.mode === 'upload' ? state.uploadSessionId : undefined,
  };

  // Abort the SSE stream after 60 s of no terminal event — prevents zombie connections
  // when the server stops responding mid-stream without closing the connection.
  const _ssAbortController = new AbortController();
  const _ssAbortTimer = setTimeout(() => _ssAbortController.abort(), 60_000);

  try {
    const resp = await fetch('/api/query/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal: _ssAbortController.signal,
    });

    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status} — ${resp.statusText}`);
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let fullAnswer = '';
    let responseDone = false;

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      // SSE events are delimited by double-newlines
      const parts = buffer.split('\n\n');
      buffer = parts.pop(); // retain incomplete trailing chunk

      for (const part of parts) {
        if (!part.startsWith('data: ')) continue;
        let chunk;
        try {
          chunk = JSON.parse(part.slice(6));
        } catch {
          console.warn('[ssa] could not parse SSE chunk:', part);
          continue;
        }

        const type = chunk.type;

        if (type === 'meta') {
          pendingCitations = chunk.citations || [];
          pendingMeta = chunk.retrieval_meta || null;
          pendingServerConf = chunk.confidence || null;
          // Source chips above the answer — Perplexity pattern
          if (pendingCitations.length > 0) {
            bubble.showSourceChips(pendingCitations);
          }
          // S1: show source count toggle immediately during streaming
          if (pendingCitations.length > 0) {
            sourceShell = bubble.createSourceShell(pendingCitations.length);
          }
          handleMetaEvent(chunk, bubble);

        } else if (type === 'token') {
          bubble.appendToken(chunk.text || '');
          fullAnswer += chunk.text || '';

        } else if (type === 'done') {
          fullAnswer = chunk.full_answer || fullAnswer;
          // S4: prefer server confidence from done event if available
          const serverConf = chunk.confidence || pendingServerConf;
          bubble.finalizeAnswer(fullAnswer);
          bubble.showSources(pendingCitations, pendingMeta, sourceShell, serverConf);
          bubble.showSuggestions(chunk.suggestions || []);
          bubble.showFeedback(rid);
          // Record assistant turn in history
          state.conversationHistory.push({ role: 'user', content: question });
          state.conversationHistory.push({ role: 'assistant', content: fullAnswer });
          updateTurnCounter();
          responseDone = true;

        } else if (type === 'complete') {
          handleCompleteEvent(chunk, bubble, question);
          updateTurnCounter();
          responseDone = true;

        } else if (type === 'heartbeat') {
          // keepalive — no action needed
        }
      }
    }

    // If stream ended without a terminal event, finalize what we have
    if (!responseDone && fullAnswer) {
      bubble.finalizeAnswer(fullAnswer);
    }

  } catch (err) {
    if (err.name === 'AbortError') {
      console.warn('[ssa] stream timed out after 60 s');
      bubble.showError('error', 'Request timed out. Please try again.');
    } else {
      console.error('[ssa] stream error:', err);
      bubble.showError('error', 'Something went wrong. Please try again.');
    }
  } finally {
    clearTimeout(_ssAbortTimer);
    state.isStreaming = false;
    if ($sendBtn) $sendBtn.classList.remove('streaming');
    syncSendButton();
    scrollToBottom();
  }
}

/* ─────────────────────────────────────────────────────────────
   SSE Event Handlers
   ───────────────────────────────────────────────────────────── */

/**
 * Handle the "meta" event — citations are ready, update confidence badge.
 * @param {Object} data   SSE meta payload
 * @param {Object} bubble Assistant bubble API
 */
function handleMetaEvent(data, bubble) {
  // The confidence badge will be properly updated in showSources (done event).
  // Source shell (toggle showing count) is created in streamQuestion before this call.
  // Nothing else needed here — bubble.setStreaming() already shows "Retrieving…".
}

/**
 * Handle "complete" — early-exit paths (greeting, not_found, refusal).
 * @param {Object} data   SSE complete payload
 * @param {Object} bubble Assistant bubble API
 * @param {string} question The original user question
 */
function handleCompleteEvent(data, bubble, question) {
  const type = data.response_type;
  const answer = data.answer || '';

  if (type === 'greeting') {
    bubble.finalizeAnswer(answer);
  } else if (type === 'not_found') {
    bubble.showError('not_found', answer || 'No information found in official sources.');
  } else if (type === 'refusal') {
    bubble.showRedirectCard(data.redirect || null, answer || '');
  } else {
    // Unknown early-exit — render as answer
    bubble.finalizeAnswer(answer);
  }

  // Add to history even for early-exit (preserves conversational context)
  if (answer && question) {
    state.conversationHistory.push({ role: 'user', content: question });
    state.conversationHistory.push({ role: 'assistant', content: answer });
  }
}

/* ─────────────────────────────────────────────────────────────
   Feedback
   ───────────────────────────────────────────────────────────── */

/**
 * POST /api/feedback with the given signal.
 * @param {string} requestId  The request ID of the turn being rated
 * @param {string} signal     'positive' | 'negative'
 */
async function submitFeedback(requestId, signal) {
  try {
    await fetch('/api/feedback', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ request_id: requestId, signal }),
    });
  } catch (err) {
    console.warn('[ssa] feedback submission failed:', err);
  }
}

/* ─────────────────────────────────────────────────────────────
   Upload Handling
   ───────────────────────────────────────────────────────────── */

/**
 * POST /api/upload with the provided File object.
 * Stores session ID in state and shows an attachment badge.
 * @param {File} file
 */
async function handleUpload(file) {
  // Guard: size check (10 MB, matches server limit message)
  const MAX_MB = 20;
  if (file.size > MAX_MB * 1024 * 1024) {
    showAttachmentBadge(`⚠️ File too large (max ${MAX_MB} MB)`, true);
    return;
  }

  showAttachmentBadge('Processing PDF...', false, true);

  const formData = new FormData();
  formData.append('file', file);

  try {
    const resp = await fetch('/api/upload', {
      method: 'POST',
      body: formData,
    });

    if (!resp.ok) {
      const err = await resp.json().catch(() => ({ detail: `HTTP ${resp.status}` }));
      showAttachmentBadge(`⚠️ Upload failed: ${err.detail || resp.statusText}`, true);
      return;
    }

    const data = await resp.json();
    state.uploadSessionId = data.upload_session_id;
    state.uploadFilename = data.filename;

    // Contract format: '✅ {filename} — {page_count} pages ⋅ {chunk_count} chunks'
    showAttachmentBadge(`✅ ${data.filename} — ${data.page_count} pages ⋅ ${data.chunk_count} chunks`, false);
  } catch (err) {
    console.error('[ssa] upload error:', err);
    showAttachmentBadge('⚠️ Upload failed — network error', true);
  }
}

/**
 * Render an attachment badge.
 * - Error/loading states go to #attachment-status (external, below input)
 * - Success state goes to #attachment-info (inline, inside input wrapper)
 * - On success: upload panel slides closed, badge replaces dropzone space
 */
function showAttachmentBadge(text, isError, loading) {
  const $inlineInfo = document.getElementById('attachment-info');
  const $statusBar  = document.getElementById('attachment-status');

  if (isError) {
    // Show error below the input; clear inline badge
    if ($inlineInfo) $inlineInfo.innerHTML = '';
    if ($statusBar) $statusBar.innerHTML = `<span class="attachment-error">${escapeHtml(text)}</span>`;
    return;
  }
  if (loading) {
    // Show loading below the input; clear inline badge
    if ($inlineInfo) $inlineInfo.innerHTML = '';
    if ($statusBar) $statusBar.innerHTML = `<span class="attachment-loading">${escapeHtml(text)}</span>`;
    return;
  }

  // Success: clear status bar, collapse the drop zone panel, show badge inline
  if ($statusBar) $statusBar.innerHTML = '';
  if ($uploadPanel) {
    $uploadPanel.classList.remove('panel-open');
    $uploadPanel.setAttribute('aria-hidden', 'true');
  }

  if ($inlineInfo) {
    $inlineInfo.innerHTML = `
      <span class="attachment-badge">
        <span class="attachment-badge-text">${escapeHtml(text)}</span>
        <button class="remove-attachment" aria-label="Remove attachment" title="Remove PDF">✕</button>
      </span>
    `;
    $inlineInfo.querySelector('.remove-attachment').addEventListener('click', clearAttachment);
  }
}

/** Remove the current upload session, clear badge, and re-show the drop zone. */
function clearAttachment() {
  state.uploadSessionId = null;
  state.uploadFilename = null;

  const $inlineInfo = document.getElementById('attachment-info');
  const $statusBar  = document.getElementById('attachment-status');
  if ($inlineInfo) $inlineInfo.innerHTML = '';
  if ($statusBar) $statusBar.innerHTML = '';
  if ($fileInput) $fileInput.value = '';

  // Re-show the drop zone if still in upload mode
  if (state.mode === 'upload' && $uploadPanel) {
    $uploadPanel.classList.add('panel-open');
    $uploadPanel.setAttribute('aria-hidden', 'false');
  }
}

/* ─────────────────────────────────────────────────────────────
   Mode Toggle
   ───────────────────────────────────────────────────────────── */

/**
 * Switch between 'official' and 'upload' modes.
 * Updates state, ARIA attributes, and upload panel visibility.
 * @param {string} newMode 'official' | 'upload'
 */
function modeToggle(newMode) {
  if (state.mode === newMode) return;
  state.mode = newMode;

  // Update button active state + ARIA
  document.querySelectorAll('.mode-btn').forEach((btn) => {
    const isActive = btn.dataset.mode === newMode;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-pressed', String(isActive));
  });

  // Always clear upload state on mode switch — prevents badge/session leaking
  clearAttachment();

  // Slide the upload panel in/out using max-height transition
  // Only show the drop zone when entering upload mode (clearAttachment reset session)
  if ($uploadPanel) {
    const show = newMode === 'upload';
    $uploadPanel.classList.toggle('panel-open', show);
    $uploadPanel.setAttribute('aria-hidden', String(!show));
  }

  // Update textarea placeholder
  if ($input) {
    $input.placeholder = newMode === 'upload'
      ? 'Ask about your uploaded PDF...'
      : 'Ask about UNC Charlotte academic policies…';
  }
}

/* ─────────────────────────────────────────────────────────────
   Send Flow
   ───────────────────────────────────────────────────────────── */

/** Read and submit the current textarea value. */
function handleSend() {
  if (!$input) return;
  const question = $input.value.trim();
  if (!question || state.isStreaming) return;

  // Upload mode: require a PDF before sending
  if (state.mode === 'upload' && !state.uploadSessionId) {
    showUploadWarning('Please upload a PDF first');
    return;
  }

  $input.value = '';
  autoResizeTextarea();
  syncSendButton();

  streamQuestion(question);
}

/**
 * Show a transient inline warning below the input-wrapper.
 * Auto-dismisses after 3 seconds.
 * @param {string} text
 */
function showUploadWarning(text) {
  // Reuse or create the warning element
  let warn = document.getElementById('upload-warning');
  if (!warn) {
    warn = document.createElement('div');
    warn.id = 'upload-warning';
    warn.className = 'upload-warning';
    warn.setAttribute('role', 'alert');
    // Insert after the input-wrapper inside .input-area
    const wrapper = document.querySelector('.input-wrapper');
    if (wrapper && wrapper.parentNode) {
      wrapper.parentNode.insertBefore(warn, wrapper.nextSibling);
    }
  }
  warn.textContent = text;
  warn.style.display = 'block';

  clearTimeout(warn._timer);
  warn._timer = setTimeout(() => { warn.style.display = 'none'; }, 3000);
}

/* ─────────────────────────────────────────────────────────────
   Security helpers
   ───────────────────────────────────────────────────────────── */

/** Escape text for safe HTML insertion. */
function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/** Escape a value for use inside an HTML attribute. */
function escapeAttr(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/* ─────────────────────────────────────────────────────────────
   Drag-and-drop on upload panel
   ───────────────────────────────────────────────────────────── */

function bindDragAndDrop(panel) {
  panel.addEventListener('dragover', (e) => {
    e.preventDefault();
    panel.classList.add('drag-over');
  });
  panel.addEventListener('dragleave', () => {
    panel.classList.remove('drag-over');
  });
  panel.addEventListener('drop', (e) => {
    e.preventDefault();
    panel.classList.remove('drag-over');
    const file = e.dataTransfer && e.dataTransfer.files[0];
    if (file && file.type === 'application/pdf') {
      handleUpload(file);
    } else if (file) {
      showAttachmentBadge('⚠️ Only PDF files are accepted', true);
    }
  });
}

/* ─────────────────────────────────────────────────────────────
   Initialisation
   ───────────────────────────────────────────────────────────── */

document.addEventListener('DOMContentLoaded', () => {
  // Resolve DOM references
  $messages    = document.getElementById('messages');
  $emptyState  = document.getElementById('empty-state');
  $input       = document.getElementById('question-input');
  $sendBtn     = document.getElementById('send-btn');
  $uploadPanel = document.getElementById('upload-panel');
  // $attachInfo resolved per-call in showAttachmentBadge / clearAttachment
  $fileInput   = document.getElementById('file-input');

  // ── Textarea: auto-resize, Enter=send, Shift+Enter=newline ──────────
  if ($input) {
    $input.addEventListener('input', () => {
      autoResizeTextarea();
      syncSendButton();
    });

    $input.addEventListener('keydown', (e) => {
      // Hide any visible suggestion chips as soon as the user types
      document.querySelectorAll('.suggestion-chips').forEach((row) => {
        if (row.style.display !== 'none') row.style.display = 'none';
      });

      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        if (!state.isStreaming && $input.value.trim()) handleSend();
      }
    });
  }

  // ── Send button ─────────────────────────────────────────────────────
  if ($sendBtn) {
    $sendBtn.addEventListener('click', handleSend);
  }

  // ── Mode toggle buttons ─────────────────────────────────────────────
  document.querySelectorAll('.mode-btn').forEach((btn) => {
    btn.addEventListener('click', () => modeToggle(btn.dataset.mode));
  });

  // ── Example chips (pre-seeded in HTML) ──────────────────────────────
  bindExampleChips();

  // ── File input change ────────────────────────────────────────────────
  if ($fileInput) {
    $fileInput.addEventListener('change', () => {
      const file = $fileInput.files[0];
      if (file) handleUpload(file);
    });
  }

  // ── Drag-and-drop on upload panel ────────────────────────────────────
  if ($uploadPanel) {
    bindDragAndDrop($uploadPanel);
  }

  // ── Scroll-to-latest button ─────────────────────────────────────────
  const $chatContainer = document.getElementById('chat-container');
  const $scrollBtn = document.createElement('button');
  $scrollBtn.className = 'scroll-bottom-btn';
  $scrollBtn.setAttribute('aria-label', 'Scroll to latest message');
  $scrollBtn.innerHTML = `
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none"
         stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"
         width="14" height="14" aria-hidden="true">
      <polyline points="6 9 12 15 18 9"></polyline>
    </svg>
    Latest
  `;
  document.body.appendChild($scrollBtn);

  // Show when user scrolls more than 200px from bottom
  let _scrollRafId = null;
  if ($chatContainer) {
    $chatContainer.addEventListener('scroll', () => {
      if (_scrollRafId) return;
      _scrollRafId = requestAnimationFrame(() => {
        _scrollRafId = null;
        const distFromBottom = $chatContainer.scrollHeight
          - $chatContainer.scrollTop
          - $chatContainer.clientHeight;
        $scrollBtn.classList.toggle('visible', distFromBottom > 200);
      });
    });
  }
  $scrollBtn.addEventListener('click', () => {
    scrollToBottom();
    $scrollBtn.classList.remove('visible');
  });

  // ── New chat button ─────────────────────────────────────────────────
  const $newChatBtn = document.getElementById('new-chat-btn');
  if ($newChatBtn) {
    $newChatBtn.addEventListener('click', () => {
      if (state.isStreaming) return; // don't reset mid-stream

      // Fade out messages
      $messages.style.transition = 'opacity .2s ease';
      $messages.style.opacity = '0';

      setTimeout(() => {
        // Reset state
        state.conversationHistory = [];
        state.answerCount = 0;
        state.contextIndicatorShown = false;

        // Clear messages DOM
        $messages.innerHTML = '';
        $messages.style.opacity = '1';
        $messages.style.transition = '';

        // Show empty state
        if ($emptyState) $emptyState.style.display = '';

        // Reset input
        if ($input) {
          $input.value = '';
          autoResizeTextarea();
          $input.focus();
        }
        syncSendButton();

        // clearAttachment already re-shows the dropzone panel if in upload mode
        clearAttachment();
      }, 200);
    });

    // Keyboard shortcut: Ctrl/Cmd + Shift + N
    document.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key === 'N') {
        e.preventDefault();
        $newChatBtn.click();
      }
    });
  }

  // ── Initial sync ─────────────────────────────────────────────────────
  syncSendButton();
  autoResizeTextarea();
});
