const JourneyExam = (() => {
  'use strict'
  const items = exam => exam.groups.flatMap(group => group.items)
  const record = value => value && typeof value === 'object' && !Array.isArray(value)
  const limit = 24
  const numericDraft = text => typeof text === 'string' && text.length <= limit && /^[0-9０-９+＋−－.,，． \-]+$/.test(text)

  // Restore only known answers and timer state. Scores are always recomputed.
  function clean(exam, raw) {
    const data = record(raw) ? raw : {}
    const drafts = record(data.answers) ? data.answers : {}
    const answers = {}
    for (const {id} of items(exam)) {
      if (numericDraft(drafts[id])) answers[id] = drafts[id]
    }
    const now = Date.now()
    const validTime = n => Number.isSafeInteger(n) && n > 0 && n <= now
    const graded = data.graded === true
    const startedAt = !graded && validTime(data.startedAt) ? data.startedAt : 0
    const elapsedMs = validTime(data.elapsedMs) ? data.elapsedMs : 0
    return {answers, graded, startedAt, elapsedMs}
  }

  function read(value) {
    if (!value || !value.trim()) return null
    if (!numericDraft(value)) return NaN
    const text = value.trim().normalize('NFKC').replace(/−/g, '-')
    // Keep incomplete inputs distinct from zero. Accept properly grouped thousands.
    if (!/^[+-]?(?:(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d*)?|\.\d+)$/.test(text)) return NaN
    return text.replace(/\D/g, '').length <= 15 ? Number(text.replace(/,/g, '')) : NaN
  }

  function mark(item, state) {
    const n = read(state.answers[item.id])
    if (n === null) return {label: '未填', correct: false, value: '未填'}
    if (!Number.isFinite(n)) return {label: '格式有误', correct: false, value: '格式有误'}
    // Comparing bounds directly includes decimal endpoints such as 0.251.
    const correct = item.answer - item.tolerance <= n && n <= item.answer + item.tolerance
    return {label: correct ? '正确' : '需订正', correct, value: n + ' ' + item.unit}
  }
  function status(questions, state) {
    let blank = 0, invalid = 0, score = 0
    for (const q of questions) {
      const n = read(state.answers[q.id])
      if (n === null) blank++
      else if (!Number.isFinite(n)) invalid++
      else if (state.graded && mark(q, state).correct) score++
    }
    return {
      text: `已作答 ${questions.length - blank - invalid} 题，未填 ${blank} 题` +
        (invalid ? `，格式有误 ${invalid} 题` : ''),
      score: `得分 ${score} / ${questions.length}`
    }
  }

  const elapsed = state => state.elapsedMs + (state.startedAt ? Math.max(0, Date.now() - state.startedAt) : 0)
  function clock(ms) {
    const seconds = Math.floor(ms / 1000)
    return [Math.floor(seconds / 60), seconds % 60].map(n => String(n).padStart(2, '0')).join(':')
  }

  function report(exam, raw) {
    const state = clean(exam, raw)
    const summary = status(items(exam), state)
    const lines = ['## ' + exam.title, '', (state.graded ? summary.score : '尚未交卷') + '　' + summary.text]
    if (state.elapsedMs || state.startedAt) lines.push('', '累计计时 ' + clock(elapsed(state)))
    let index = 0
    for (const group of exam.groups) {
      lines.push('', '### ' + group.title, '', group.given, '')
      for (const q of group.items) {
        const {value, label, correct} = mark(q, state)
        lines.push(`${++index}. ${q.prompt}　作答 ${value}` + (state.graded ? '　' + label : ''))
        if (state.graded && !correct) lines.push('', '    **订正**　' + q.solution, '', '    复习位置 #' + q.ref, '')
      }
    }
    return lines
  }

  function mount(root, exam, state, {save, esc, link}) {
    const questions = items(exam)
    const get = selector => root.querySelector(selector)
    let interval
    function tick() {
      const ms = elapsed(state)
      get('[data-clock]').textContent = '累计计时 ' + clock(ms)
      get('[data-overtime]').hidden = state.graded || ms < exam.minutes * 60000
    }
    function refreshClock() {
      clearInterval(interval)
      tick()
      if (state.startedAt) interval = setInterval(tick, 1000)
      const timer = get('[data-timer]')
      if (timer) timer.textContent = state.startedAt ? '暂停计时' : state.elapsedMs ? '继续计时' : '开始计时'
    }
    function pause() {
      state.elapsedMs = elapsed(state)
      state.startedAt = 0
    }
    function field(q, number) {
      const result = state.graded ? mark(q, state) : null
      const feedback = result ? `
        <div data-feedback="${q.id}">
          <p class="${result.correct ? 'j-good' : 'j-bad'}"><strong>${result.label}</strong>　参考值 ${esc(String(q.answer))} ${esc(q.unit)}</p>
          <p><strong>解</strong>　${esc(q.solution)}</p>
          <p class="j-muted">复习　${link(q.ref)}</p>
        </div>` : ''
      return `<div class="j-answer">
        <label><strong>${number}．</strong>${esc(q.prompt)}
          <span class="j-actions">
            <input type="text" inputmode="decimal" data-q="${q.id}" maxlength="${limit}"
              autocomplete="off" spellcheck="false" aria-describedby="j-issue-${q.id}" ${state.graded ? 'readonly' : ''}>
            <span class="j-muted">${esc(q.unit)}${q.tolerance ? '　允许误差 ±' + q.tolerance : ''}</span>
          </span>
        </label>
        <p class="j-bad" id="j-issue-${q.id}" hidden>请填写十进制数，最多 15 位数字，小数点用“.”，不必填写单位。</p>
        ${feedback}
      </div>`
    }
    function validate(input) {
      const invalid = Number.isNaN(read(input.value))
      input.setAttribute('aria-invalid', String(invalid))
      get('#j-issue-' + input.dataset.q).hidden = !invalid
    }
    function render() {
      const summary = status(questions, state)
      let index = 0
      root.innerHTML = `<div class="j-panel" data-exam-head tabindex="-1">
        <h2>${esc(exam.title)}</h2>
        <p>${esc(exam.intro)}</p>
        <div class="j-actions">
          <span>建议用时 ${exam.minutes} 分钟</span>
          <span data-clock role="timer"></span>
          ${state.graded ? '' : '<button type="button" data-timer></button>'}
        </div>
        <p data-overtime class="j-muted" hidden>已到建议用时，仍可继续作答。</p>
        <p data-progress aria-live="polite">${summary.text}</p>
        ${state.graded ? `<div class="j-actions">
            <strong data-score>${summary.score}</strong>
            <button type="button" data-retake>清空并重做</button>
          </div>` : '<p class="j-muted">计时可选。离开本页后仍继续计时，如需中断请先暂停。每题 1 分，未填题不计分。</p>'}
      </div>
      ${exam.groups.map(group => `<div class="j-panel">
        <h3>${esc(group.title)}</h3>
        <p class="j-box">${esc(group.given)}</p>
        ${group.items.map(q => field(q, ++index)).join('')}
      </div>`).join('')}
      ${state.graded ? '' : `<div class="j-panel j-actions">
        <span data-summary>${summary.text}</span>
        <button type="button" class="j-primary" data-grade>交卷并查看解析</button>
      </div>`}`
      for (const input of root.querySelectorAll('input[data-q]')) {
        input.value = state.answers[input.dataset.q] || ''
        if (!state.graded) validate(input)
      }
      refreshClock()
    }
    function onInput(event) {
      const input = event.target
      if (state.graded || !input.matches('input[data-q]')) return
      const id = input.dataset.q
      if (!questions.some(q => q.id === id)) return
      if (input.value) state.answers[id] = input.value
      else delete state.answers[id]
      validate(input)
      const text = status(questions, state).text
      get('[data-progress]').textContent = text
      get('[data-summary]').textContent = text
      save()
    }
    function onClick(event) {
      const button = event.target.closest('button')
      if (!button || !root.contains(button)) return
      if (button.hasAttribute('data-timer') && !state.graded) {
        if (state.startedAt) pause()
        else state.startedAt = Date.now()
        save()
        refreshClock()
        return
      }
      if (button.hasAttribute('data-grade') && !state.graded) {
        const invalid = get('input[aria-invalid="true"]')
        if (invalid) {
          invalid.focus()
          return
        }
        pause()
        state.graded = true
      } else if (button.hasAttribute('data-retake') && state.graded) {
        Object.assign(state, clean(exam))
      } else return
      save()
      render()
      const head = get('[data-exam-head]')
      head.focus({preventScroll: true})
      head.scrollIntoView({block: 'start'})
    }
    render()
    root.addEventListener('input', onInput)
    root.addEventListener('click', onClick)
    return () => {
      clearInterval(interval)
      root.removeEventListener('input', onInput)
      root.removeEventListener('click', onClick)
    }
  }
  return {clean, report, mount}
})();
