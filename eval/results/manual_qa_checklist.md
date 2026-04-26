# Manual QA Checklist — UNC Charlotte Academic Policy Assistant

Run with `streamlit run app.py` and verify each item manually.

## A. First Load State

- [ ] App loads without errors
- [ ] Header shows title and subtitle
- [ ] No sidebar visible
- [ ] Mode selector visible with "Official Policies" and "Uploaded PDF" options
- [ ] "Official Policies" selected by default
- [ ] No "Clear chat" or "Remove PDF" buttons visible (no messages, no upload)
- [ ] Divider visible below header
- [ ] No file uploader visible (only appears in "Uploaded PDF" mode)
- [ ] Chat input visible at bottom with placeholder text
- [ ] Footer caption visible

## B. Greeting / Help Flow

- [ ] Type "hi" → assistant bubble with capability list, no citations, no evidence indicator
- [ ] Type "help" → same greeting response
- [ ] Type "what can you do?" → same greeting response
- [ ] Type "hi what is the gpa policy" → NOT a greeting, gets a real answer with citations

## C. Normal Question Flow (Official Policies mode)

- [ ] Ensure "Official Policies" mode is selected
- [ ] Type "What is the grade replacement limit?" → answer with citations
- [ ] Answer appears in assistant chat bubble (not raw text)
- [ ] Sources expander visible inside assistant bubble, expanded on first render
- [ ] Evidence indicator shows "Using: Official sources only"
- [ ] User question appears in user chat bubble above the answer
- [ ] "Clear chat" button now visible in utility area

## D. Conversation History

- [ ] Ask a second question → both Q&A pairs visible
- [ ] Scroll up to see previous messages
- [ ] Sources expander on older messages is collapsed (not expanded)
- [ ] Click "Clear chat" → all messages removed, button disappears

## E. Not Found / Refusal Rendering

- [ ] Type "What is the parking fine?" → `st.info` bubble with exact Not Found text
- [ ] No citations, no evidence indicator
- [ ] Type "How do I apply for OPT?" → `st.warning` bubble with refusal
- [ ] Redirect link button visible ("Visit International Student & Scholar Office")
- [ ] No citations

## F. Mode Switching

- [ ] Switch to "Uploaded PDF" mode → file uploader appears
- [ ] Switch back to "Official Policies" → uploader disappears
- [ ] In "Uploaded PDF" mode without a file, type a question → info message: "Please upload a UNC Charlotte PDF to use Uploaded PDF mode."

## G. Upload Flow — Valid UNC Charlotte PDF

- [ ] Switch to "Uploaded PDF" mode
- [ ] Upload a UNC Charlotte branded PDF → spinner → success chip appears
- [ ] Chip shows filename, page count, chunk count
- [ ] "Remove PDF" button appears in utility area
- [ ] Ask a relevant question → answer from uploaded content
- [ ] Evidence indicator shows "Using: Uploaded PDF only"

## H. Upload Flow — Non-UNC PDF

- [ ] Upload a non-UNC PDF → warning message appears
- [ ] No success chip, no "Remove PDF" button

## I. Upload Removal

- [ ] With upload active, click "Remove PDF" → chip disappears, uploader reappears
- [ ] Ask a question without re-uploading → guard message appears

## J. Mode Independence

- [ ] Upload a PDF in "Uploaded PDF" mode, ask a question
- [ ] Switch to "Official Policies" mode → ask same question → answer from official sources only, no upload citations
- [ ] Switch back to "Uploaded PDF" → upload chip still visible, upload still active

## K. Generic Upload Blocking

- [ ] In any mode, type "tell me about this pdf" → refusal
- [ ] Type "summarize the document" → refusal
- [ ] Type "what is this document about" → refusal

## L. Edge Cases

- [ ] Very long question → answer renders without UI breakage
- [ ] Rapid consecutive questions → no UI state corruption
- [ ] Refresh page → clean state, no stale messages

## Notes

Tester: _______________  Date: _______________

Known limitations:
- Streamlit file_uploader resets on page refresh (upload state is session-only)
- Evidence indicator is absent on greeting, refusal, and not-found (by design)
- Uploaded PDF mode is still UNC Charlotte only — validation and OOS exclusions still apply
