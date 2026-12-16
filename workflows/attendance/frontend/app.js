import { getRuntimeConfig } from './config.js';

const MONTH_NAMES = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];

const STATUS_LABELS = {
  office: 'Office',
  office_work: 'Office Work',
  leave: 'Leave',
  holiday: 'Holiday',
  wfh: 'WFH',
  weekend: 'Weekend',
  upcoming: 'Upcoming',
};

const state = {
  year: null,
  month: null,
  quarter: null,
  selectedDay: null,
  statusData: null,
  calendarData: null,
  timerHandle: null,
  calendarRequest: 0,
  statusRequest: 0,
};

const els = {
  toggleLabel: document.querySelector('#quickToggleBtn span'),
  dayError: document.getElementById('dayError'),
  timezoneSubtitle: document.getElementById('timezoneSubtitle'),
  liveStatusPill: document.getElementById('liveStatusPill'),
  liveStatusLabel: document.getElementById('liveStatusLabel'),
  liveTimer: document.getElementById('liveTimer'),
  quickToggleBtn: document.getElementById('quickToggleBtn'),
  openSettingsBtn: document.getElementById('openSettingsBtn'),
  bannerSettingsBtn: document.getElementById('bannerSettingsBtn'),
  connectionBanner: document.getElementById('connectionBanner'),
  connectionBannerMsg: document.getElementById('connectionBannerMsg'),
  quarterSelect: document.getElementById('quarterSelect'),
  qtdPercent: document.getElementById('qtdPercent'),
  qtdRatio: document.getElementById('qtdRatio'),
  qtdProgressFill: document.getElementById('qtdProgressFill'),
  qtdTargetMarker: document.getElementById('qtdTargetMarker'),
  targetChip: document.getElementById('targetChip'),
  fullPercent: document.getElementById('fullPercent'),
  fullRatio: document.getElementById('fullRatio'),
  fullProgressFill: document.getElementById('fullProgressFill'),
  fullTargetMarker: document.getElementById('fullTargetMarker'),
  targetGuidance: document.getElementById('targetGuidance'),
  totalHoursLabel: document.getElementById('totalHoursLabel'),
  countOffice: document.getElementById('countOffice'),
  countOfficeWork: document.getElementById('countOfficeWork'),
  countHoliday: document.getElementById('countHoliday'),
  countLeave: document.getElementById('countLeave'),
  countWfh: document.getElementById('countWfh'),
  monthTitle: document.getElementById('monthTitle'),
  prevMonthBtn: document.getElementById('prevMonthBtn'),
  nextMonthBtn: document.getElementById('nextMonthBtn'),
  todayBtn: document.getElementById('todayBtn'),
  calendarGrid: document.getElementById('calendarGrid'),
  dayDialog: document.getElementById('dayDialog'),
  dayDialogForm: document.getElementById('dayDialogForm'),
  dayDialogTitle: document.getElementById('dayDialogTitle'),
  dayDialogSubtitle: document.getElementById('dayDialogSubtitle'),
  dayTrackedTotal: document.getElementById('dayTrackedTotal'),
  daySessionList: document.getElementById('daySessionList'),
  dayNoteInput: document.getElementById('dayNoteInput'),
  resetDayOverrideBtn: document.getElementById('resetDayOverrideBtn'),
  closeDayDialogBtn: document.getElementById('closeDayDialogBtn'),
  cancelDayDialogBtn: document.getElementById('cancelDayDialogBtn'),
  settingsDialog: document.getElementById('settingsDialog'),
  settingsDialogForm: document.getElementById('settingsDialogForm'),
  apiBaseUrlInput: document.getElementById('apiBaseUrlInput'),
  apiKeyInput: document.getElementById('apiKeyInput'),
  settingsTestResult: document.getElementById('settingsTestResult'),
  closeSettingsDialogBtn: document.getElementById('closeSettingsDialogBtn'),
  testConnectionBtn: document.getElementById('testConnectionBtn'),
  resetSettingsBtn: document.getElementById('resetSettingsBtn'),
};

function installClosedByFallback(dialog) {
  if ('closedBy' in HTMLDialogElement.prototype) return;
  dialog.addEventListener('click', (event) => {
    if (event.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    const isInside =
      rect.top <= event.clientY &&
      event.clientY <= rect.top + rect.height &&
      rect.left <= event.clientX &&
      event.clientX <= rect.left + rect.width;
    if (!isInside) {
      dialog.close();
    }
  });
}

function parseIsoDateParts(isoDate) {
  if (typeof Temporal !== 'undefined' && Temporal.PlainDate) {
    const plain = Temporal.PlainDate.from(isoDate);
    return { year: plain.year, month: plain.month, day: plain.day };
  }
  const [y, m, d] = isoDate.split('-').map(Number);
  return { year: y, month: m, day: d };
}

function formatPlainDateLabel(isoDate) {
  const { year, month, day } = parseIsoDateParts(isoDate);
  const weekdayNames = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  // Zeller-like / UTC-anchored weekday purely from integer parts (never viewer local drift)
  const utcDayIndex = new Date(Date.UTC(year, month - 1, day)).getUTCDay();
  const monBased = (utcDayIndex + 6) % 7;
  return `${weekdayNames[monBased]}, ${MONTH_NAMES[month - 1]} ${day}, ${year}`;
}

function formatDurationClock(totalSeconds) {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const hrs = String(Math.floor(safe / 3600)).padStart(2, '0');
  const mins = String(Math.floor((safe % 3600) / 60)).padStart(2, '0');
  const secs = String(safe % 60).padStart(2, '0');
  return `${hrs}:${mins}:${secs}`;
}

function formatHoursMinutes(totalMinutes) {
  const hrs = Math.floor(totalMinutes / 60);
  const mins = totalMinutes % 60;
  if (hrs === 0) return `${mins}m`;
  return `${hrs}h ${mins}m`;
}

function formatTimeShort(isoTimestamp) {
  const dt = new Date(isoTimestamp);
  return dt.toLocaleTimeString([], {
    hour: '2-digit', minute: '2-digit', timeZone: state.statusData?.timezone,
  });
}

async function apiFetch(path, options = {}) {
  const cfg = getRuntimeConfig();
  const headers = new Headers(options.headers || {});
  if (cfg.apiKey) {
    headers.set('X-API-Key', cfg.apiKey);
  }
  if (options.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const response = await fetch(`${cfg.apiBaseUrl}${path}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const errBody = await response.json();
      if (errBody.detail) detail = errBody.detail;
    } catch {
      // keep default HTTP status message
    }
    throw Object.assign(new Error(detail), { status: response.status });
  }
  return response.json();
}

function stopLiveTimer() {
  if (state.timerHandle !== null) {
    clearInterval(state.timerHandle);
    state.timerHandle = null;
  }
}

function renderLiveStatus(statusData) {
  state.statusData = statusData;
  const { year, month, day } = parseIsoDateParts(statusData.today);
  const weekday = new Date(Date.UTC(year, month - 1, day)).toLocaleDateString('en-GB', {
    weekday: 'long', timeZone: 'UTC',
  });
  els.timezoneSubtitle.textContent = `${weekday}, ${day} ${MONTH_NAMES[month - 1].slice(0, 3)}`;
  document.getElementById('timezone').textContent = statusData.timezone;
  els.quickToggleBtn.disabled = false;

  stopLiveTimer();
  if (statusData.is_in_office && statusData.active_session) {
    els.liveStatusPill.dataset.state = 'active';
    els.liveStatusLabel.textContent = 'In office';
    els.liveTimer.hidden = false;
    els.toggleLabel.textContent = 'Check out';

    const baseElapsed = statusData.active_session.elapsed_seconds;
    const syncedAtMs = Date.now();
    const updateTick = () => {
      const extraSec = Math.floor((Date.now() - syncedAtMs) / 1000);
      els.liveTimer.textContent = formatDurationClock(baseElapsed + extraSec);
    };
    updateTick();
    state.timerHandle = setInterval(updateTick, 1000);
  } else {
    els.liveStatusPill.dataset.state = 'idle';
    els.liveStatusLabel.textContent =
      statusData.today_total_seconds > 0
        ? `${formatHoursMinutes(Math.floor(statusData.today_total_seconds / 60))} logged`
        : 'Not checked in';
    els.liveTimer.hidden = true;
    els.toggleLabel.textContent = 'Check in';
  }
}

function renderQuarterSummary(summary) {
  const targetPct = Math.min(100, Math.max(0, summary.target_percentage));
  for (const option of els.quarterSelect.options) {
    option.textContent = `Q${option.value} ${summary.year}`;
  }
  els.quarterSelect.value = String(summary.quarter);
  els.quarterSelect.disabled = false;
  els.targetChip.textContent = `Target ${targetPct}%`;

  els.qtdPercent.textContent = `${summary.qtd_percentage.toFixed(1)}%`;
  els.qtdRatio.textContent = `${summary.wfo_days_qtd} of ${summary.working_days_qtd} working days`;
  els.qtdProgressFill.style.width = `${Math.min(100, summary.qtd_percentage)}%`;
  els.qtdTargetMarker.style.left = `${targetPct}%`;

  els.fullPercent.textContent = `${summary.full_quarter_percentage.toFixed(1)}%`;
  els.fullRatio.textContent = `${summary.wfo_days_full} of ${summary.working_days_full} working days`;
  els.fullProgressFill.style.width = `${Math.min(100, summary.full_quarter_percentage)}%`;
  els.fullTargetMarker.style.left = `${targetPct}%`;

  const needed = summary.days_needed_for_target;
  const remaining = summary.remaining_weekdays;
  if (needed === 0) {
    els.targetGuidance.textContent = 'Quarterly target reached.';
  } else if (remaining === 0) {
    els.targetGuidance.textContent = `${needed} office ${needed === 1 ? 'day' : 'days'} short of target.`;
  } else {
    const days = `${needed} more office ${needed === 1 ? 'day' : 'days'}`;
    const left = `${remaining} ${remaining === 1 ? 'weekday' : 'weekdays'} left`;
    els.targetGuidance.textContent = needed > remaining
      ? `${days} needed, but only ${left}.`
      : `${days} to reach your target. ${left}.`;
  }

  els.totalHoursLabel.textContent = `${formatHoursMinutes(summary.total_office_minutes)} in office`;
  els.countOffice.textContent = String(summary.office_days_full);
  els.countOfficeWork.textContent = String(summary.office_work_days_full);
  els.countHoliday.textContent = String(summary.holiday_days_full ?? 0);
  els.countLeave.textContent = String(summary.leave_days_full);
  els.countWfh.textContent = String(summary.wfh_days_qtd);
}

function renderCalendar(calendarData) {
  state.calendarData = calendarData;
  state.year = calendarData.year;
  state.month = calendarData.month;
  state.quarter = calendarData.quarter;

  els.monthTitle.textContent = `${MONTH_NAMES[calendarData.month - 1]} ${calendarData.year}`;
  renderQuarterSummary(calendarData.quarter_summary);

  els.calendarGrid.replaceChildren();
  if (!calendarData.days.length) return;

  function addSpacer() {
    const spacer = document.createElement('div');
    spacer.className = 'day-spacer';
    spacer.setAttribute('aria-hidden', 'true');
    els.calendarGrid.appendChild(spacer);
  }

  const leadingEmpty = calendarData.days[0].day_of_week;
  for (let i = 0; i < leadingEmpty; i += 1) addSpacer();

  for (const day of calendarData.days) {
    const { day: dayNum } = parseIsoDateParts(day.date);
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'day-cell';
    if (day.is_today) {
      btn.classList.add('is-today');
      btn.setAttribute('aria-current', 'date');
    }
    btn.dataset.status = day.effective_status;
    btn.dataset.date = day.date;

    const statusLabel = STATUS_LABELS[day.effective_status] || day.effective_status;
    btn.setAttribute(
      'aria-label',
      `${formatPlainDateLabel(day.date)}: ${statusLabel}${day.is_overridden ? ' (manual)' : ''}`
    );

    btn.title = btn.getAttribute('aria-label');
    const topRow = document.createElement('div');
    topRow.className = 'day-cell-top';
    const numSpan = document.createElement('span');
    numSpan.className = 'day-num';
    numSpan.textContent = String(dayNum);
    topRow.appendChild(numSpan);

    if (day.is_overridden) {
      const dot = document.createElement('span');
      dot.className = 'override-dot';
      dot.title = 'Manually set';
      topRow.appendChild(dot);
    }

    const bottomRow = document.createElement('div');
    bottomRow.className = 'day-cell-bottom';
    if (day.total_office_minutes > 0) {
      const hoursTag = document.createElement('span');
      hoursTag.className = 'day-hours';
      hoursTag.textContent = formatHoursMinutes(day.total_office_minutes);
      bottomRow.appendChild(hoursTag);
    }

    btn.append(topRow, bottomRow);
    btn.addEventListener('click', () => openDayDialog(day));
    els.calendarGrid.appendChild(btn);
  }
  while (els.calendarGrid.childElementCount % 7) addSpacer();
}

function openDayDialog(day) {
  els.dayError.textContent = '';
  state.selectedDay = day;
  els.dayDialogTitle.textContent = formatPlainDateLabel(day.date);
  els.dayDialogSubtitle.textContent = day.is_overridden
    ? 'Manually set'
    : 'Automatic status';
  els.dayTrackedTotal.textContent = formatHoursMinutes(day.total_office_minutes);

  const hint = document.getElementById('automaticDayHint');
  hint.hidden = day.is_overridden || day.sessions.length > 0;
  hint.textContent = day.effective_status === 'wfh'
    ? 'WFH is the default for weekdays without a check-in. There’s no saved entry to delete.'
    : 'No saved entry to delete.';

  els.daySessionList.replaceChildren();
  for (const session of day.sessions) {
    const li = document.createElement('li');
    const inText = formatTimeShort(session.check_in_at);
    const outText = session.check_out_at
      ? formatTimeShort(session.check_out_at)
      : 'Active';
    const durMin =
      session.duration_seconds !== null
        ? Math.floor(session.duration_seconds / 60)
        : null;
    li.textContent =
      durMin !== null
        ? `${inText} – ${outText} (${formatHoursMinutes(durMin)})${session.auto_closed ? ' [auto-closed]' : ''}`
        : `${inText} – ${outText}`;
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.textContent = 'Delete';
    remove.setAttribute('aria-label', `Delete session from ${inText} to ${outText}`);
    remove.addEventListener('click', () => {
      const impact = session.check_out_at
        ? 'This removes the recorded time for this session.'
        : 'This stops the timer and discards the recorded time.';
      deleteEntry(day, `sessions/${encodeURIComponent(session.id)}`,
        `Delete the ${inText} – ${outText} session on ${formatPlainDateLabel(day.date)}?\n\n${impact}`);
    });
    li.appendChild(remove);
    els.daySessionList.appendChild(li);
  }

  const defaultChoice =
    day.manual_status ||
    (['office', 'office_work', 'leave', 'holiday', 'wfh'].includes(day.effective_status)
      ? day.effective_status
      : 'office');

  const radios = els.dayDialogForm.querySelectorAll('input[name="dayStatus"]');
  for (const radio of radios) {
    radio.checked = radio.value === defaultChoice;
  }

  els.dayNoteInput.value = day.note || '';
  els.resetDayOverrideBtn.hidden = !day.is_overridden;
  els.dayDialog.showModal();
}

function openSettingsDialog() {
  const cfg = getRuntimeConfig();
  els.apiBaseUrlInput.value = cfg.apiBaseUrl;
  els.apiKeyInput.value = cfg.apiKey;
  els.settingsTestResult.textContent = '';
  els.settingsDialog.showModal();
}

function showRequestError(err) {
  if (els.dayDialog.open) {
    els.dayError.textContent = err.message;
    els.dayDialog.scrollTop = 0;
    return;
  }
  const auth = err.status === 401;
  els.connectionBanner.querySelector('strong').textContent = auth
    ? 'API key required'
    : 'Attendance request failed';
  els.connectionBannerMsg.textContent = auth
    ? 'Open Configure API and save a valid key for this browser.'
    : err.message;
  els.connectionBanner.hidden = false;
}

async function refreshAll() {
  const request = ++state.statusRequest;
  const calendarRequest = ++state.calendarRequest;
  try {
    const statusData = await apiFetch('/api/v1/attendance/status');
    if (request !== state.statusRequest) return;
    renderLiveStatus(statusData);
    if (calendarRequest !== state.calendarRequest) return;

    if (state.year === null || state.month === null) {
      const todayParts = parseIsoDateParts(statusData.today);
      state.year = todayParts.year;
      state.month = todayParts.month;
    }

    await loadCalendarMonth(state.year, state.month);
  } catch (err) {
    if (request !== state.statusRequest) return;
    stopLiveTimer();
    state.statusData = null;
    els.liveStatusPill.dataset.state = 'idle';
    els.liveStatusLabel.textContent = 'No status';
    els.timezoneSubtitle.textContent = 'Today';
    els.liveTimer.hidden = true;
    els.quickToggleBtn.disabled = true;
    els.toggleLabel.textContent = 'Check in';
    showRequestError(err);
  }
}

async function loadCalendarMonth(year, month) {
  const request = ++state.calendarRequest;
  try {
    const calendarData = await apiFetch(
      `/api/v1/attendance/calendar?year=${year}&month=${month}`
    );
    if (request !== state.calendarRequest) return;
    renderCalendar(calendarData);
    if (state.statusData) els.connectionBanner.hidden = true;
  } catch (err) {
    if (request === state.calendarRequest) showRequestError(err);
  }
}

els.quickToggleBtn.addEventListener('click', async () => {
  els.quickToggleBtn.disabled = true;
  try {
    await apiFetch('/api/v1/attendance/toggle', { method: 'POST' });
    await refreshAll();
  } catch (err) {
    showRequestError(err);
    els.quickToggleBtn.disabled = false;
  }
});

els.prevMonthBtn.addEventListener('click', () => {
  if (state.year === null || state.month === null) return;
  let y = state.year;
  let m = state.month - 1;
  if (m < 1) {
    m = 12;
    y -= 1;
  }
  loadCalendarMonth(y, m);
});

els.nextMonthBtn.addEventListener('click', () => {
  if (state.year === null || state.month === null) return;
  let y = state.year;
  let m = state.month + 1;
  if (m > 12) {
    m = 1;
    y += 1;
  }
  loadCalendarMonth(y, m);
});

els.todayBtn.addEventListener('click', async () => {
  state.year = null;
  state.month = null;
  await refreshAll();
});

els.quarterSelect.addEventListener('change', () => {
  const quarter = Number(els.quarterSelect.value);
  els.quarterSelect.value = String(state.quarter);
  loadCalendarMonth(state.year, (quarter - 1) * 3 + 1);
});

els.dayDialogForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!state.selectedDay) return;
  const selected = els.dayDialogForm.querySelector(
    'input[name="dayStatus"]:checked'
  );
  if (!selected) return;

  try {
    await apiFetch(`/api/v1/attendance/days/${state.selectedDay.date}`, {
      method: 'PUT',
      body: JSON.stringify({
        status: selected.value,
        note: els.dayNoteInput.value.trim() || null,
      }),
    });
    els.dayDialog.close();
    await refreshAll();
  } catch (err) {
    showRequestError(err);
  }
});

async function deleteEntry(day, path, message) {
  if (!window.confirm(message)) return;
  els.dayDialogForm.inert = true;
  try {
    await apiFetch(`/api/v1/attendance/days/${day.date}/${path}`, { method: 'DELETE' });
    els.dayDialog.close();
    await refreshAll();
  } catch (err) {
    showRequestError(err);
  } finally {
    els.dayDialogForm.inert = false;
  }
}

els.resetDayOverrideBtn.addEventListener('click', () => {
  const day = state.selectedDay;
  if (!day?.is_overridden) return;
  deleteEntry(day, 'override',
    `Delete the ${STATUS_LABELS[day.manual_status]} status and note for ${formatPlainDateLabel(day.date)}?\n\nAutomatic tracking will resume. Recorded sessions will stay.`);
});

els.closeDayDialogBtn.addEventListener('click', () => els.dayDialog.close());
els.cancelDayDialogBtn.addEventListener('click', () => els.dayDialog.close());

els.openSettingsBtn.addEventListener('click', openSettingsDialog);
els.bannerSettingsBtn.addEventListener('click', openSettingsDialog);
els.closeSettingsDialogBtn.addEventListener('click', () =>
  els.settingsDialog.close()
);

els.testConnectionBtn.addEventListener('click', async () => {
  const base = els.apiBaseUrlInput.value.trim().replace(/\/+$/, '');
  const key = els.apiKeyInput.value.trim();
  els.settingsTestResult.textContent = 'Testing connection…';
  try {
    const headers = new Headers();
    if (key) headers.set('X-API-Key', key);
    const resp = await fetch(`${base}/api/v1/attendance/status`, { headers });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    els.settingsTestResult.textContent = `Connected (${data.timezone}).`;
  } catch (err) {
    els.settingsTestResult.textContent = `Connection failed: ${err.message}`;
  }
});

els.settingsDialogForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  localStorage.setItem(
    'mi_api_base_url',
    els.apiBaseUrlInput.value.trim().replace(/\/+$/, '')
  );
  localStorage.setItem('mi_api_key', els.apiKeyInput.value.trim());
  els.settingsDialog.close();
  await refreshAll();
});

els.resetSettingsBtn.addEventListener('click', async () => {
  localStorage.removeItem('mi_api_base_url');
  localStorage.removeItem('mi_api_key');
  const cfg = getRuntimeConfig();
  els.apiBaseUrlInput.value = cfg.apiBaseUrl;
  els.apiKeyInput.value = cfg.apiKey;
  els.settingsTestResult.textContent = 'Reset to defaults.';
});

installClosedByFallback(els.dayDialog);
installClosedByFallback(els.settingsDialog);
refreshAll();
