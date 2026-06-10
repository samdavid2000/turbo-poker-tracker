const MONTH_LABELS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December"
];

function formatCurrency(amount) {
  const sign = amount < 0 ? "-" : "";
  return `${sign}$${Math.abs(amount).toFixed(2)}`;
}

function formatFriendlyDate(value) {
  if (!value) {
    return "Choose the date the session actually happened.";
  }

  const date = new Date(`${value}T12:00:00`);
  return new Intl.DateTimeFormat("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric"
  }).format(date);
}

function toIsoDate(date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function daysInMonth(year, monthNumber) {
  return new Date(year, monthNumber, 0).getDate();
}

function populateSelectOptions(select, options, selectedValue) {
  select.innerHTML = "";
  for (const option of options) {
    const element = document.createElement("option");
    element.value = String(option.value);
    element.textContent = option.label;
    if (String(option.value) === String(selectedValue)) {
      element.selected = true;
    }
    select.appendChild(element);
  }
}

function syncDateControl(control, nextDate) {
  const hiddenInput = control.querySelector("[data-date-input]");
  const monthSelect = control.querySelector("[data-date-month]");
  const daySelect = control.querySelector("[data-date-day]");
  const yearSelect = control.querySelector("[data-date-year]");
  const preview = control.querySelector("[data-date-preview]");
  if (!hiddenInput || !monthSelect || !daySelect || !yearSelect || !preview) {
    return;
  }

  const year = nextDate.getFullYear();
  const monthNumber = nextDate.getMonth() + 1;
  const day = nextDate.getDate();

  const currentYear = new Date().getFullYear();
  const startYear = Math.min(currentYear - 10, year - 1);
  const endYear = Math.max(currentYear + 3, year + 1);
  populateSelectOptions(
    yearSelect,
    Array.from({ length: endYear - startYear + 1 }, (_, index) => {
      const optionYear = startYear + index;
      return { value: optionYear, label: String(optionYear) };
    }),
    year
  );
  populateSelectOptions(
    monthSelect,
    MONTH_LABELS.map((label, index) => ({
      value: index + 1,
      label
    })),
    monthNumber
  );
  populateSelectOptions(
    daySelect,
    Array.from({ length: daysInMonth(year, monthNumber) }, (_, index) => ({
      value: index + 1,
      label: String(index + 1)
    })),
    day
  );

  hiddenInput.value = toIsoDate(nextDate);
  preview.textContent = formatFriendlyDate(hiddenInput.value);
}

function readSelectedDate(control) {
  const monthSelect = control.querySelector("[data-date-month]");
  const daySelect = control.querySelector("[data-date-day]");
  const yearSelect = control.querySelector("[data-date-year]");
  if (!monthSelect || !daySelect || !yearSelect) {
    return new Date();
  }

  const year = Number(yearSelect.value);
  const monthNumber = Number(monthSelect.value);
  const day = Number(daySelect.value);
  return new Date(year, monthNumber - 1, day, 12, 0, 0, 0);
}

function setupDateControls(root = document) {
  const controls = root.querySelectorAll("[data-date-control]");
  for (const control of controls) {
    if (control.dataset.ready === "true") {
      continue;
    }

    const hiddenInput = control.querySelector("[data-date-input]");
    const monthSelect = control.querySelector("[data-date-month]");
    const daySelect = control.querySelector("[data-date-day]");
    const yearSelect = control.querySelector("[data-date-year]");
    const shortcutButtons = control.querySelectorAll("[data-date-offset]");
    if (!hiddenInput || !monthSelect || !daySelect || !yearSelect) {
      continue;
    }

    const initialDate = hiddenInput.value
      ? new Date(`${hiddenInput.value}T12:00:00`)
      : new Date();
    syncDateControl(control, initialDate);

    const applySelectedDate = () => {
      const selectedDate = readSelectedDate(control);
      syncDateControl(control, selectedDate);
    };

    monthSelect.addEventListener("change", applySelectedDate);
    daySelect.addEventListener("change", applySelectedDate);
    yearSelect.addEventListener("change", applySelectedDate);

    for (const button of shortcutButtons) {
      button.addEventListener("click", () => {
        const offset = Number(button.dataset.dateOffset || "0");
        const nextDate = new Date();
        nextDate.setHours(12, 0, 0, 0);
        nextDate.setDate(nextDate.getDate() + offset);
        syncDateControl(control, nextDate);
      });
    }

    control.dataset.ready = "true";
  }
}

function setupProfitCalculator(root = document) {
  const buyInInput = root.querySelector('input[name="buy_in"]');
  const cashOutInput = root.querySelector('input[name="cash_out"]');
  const output = root.querySelector("[data-profit-output]");
  if (!buyInInput || !cashOutInput || !output) {
    return;
  }

  const updateProfit = () => {
    const buyIn = Number.parseFloat(buyInInput.value || "0");
    const cashOut = Number.parseFloat(cashOutInput.value || "0");
    const profit = cashOut - buyIn;
    output.textContent = formatCurrency(profit);
    output.classList.toggle("text-emerald-300", profit >= 0);
    output.classList.toggle("text-rose-300", profit < 0);
  };

  buyInInput.addEventListener("input", updateProfit);
  cashOutInput.addEventListener("input", updateProfit);
  updateProfit();
}

function compactTimelineLabel(label) {
  if (!label) {
    return "";
  }

  const [datePart] = label.split("·");
  const trimmed = datePart.trim();
  const parsedDate = new Date(`${trimmed}T12:00:00`);
  if (Number.isNaN(parsedDate.getTime())) {
    return trimmed;
  }

  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric"
  }).format(parsedDate);
}

const chartInstances = new WeakMap();

function chartPalette(style) {
  if (style === "bankroll") {
    return {
      line: "#facc15",
      areaTop: "rgba(250, 204, 21, 0.32)",
      areaBottom: "rgba(250, 204, 21, 0.02)",
      point: "#fde68a",
      barPositive: "#facc15",
      barNegative: "#f59e0b"
    };
  }

  if (style === "cumulative") {
    return {
      line: "#38bdf8",
      areaTop: "rgba(56, 189, 248, 0.30)",
      areaBottom: "rgba(56, 189, 248, 0.03)",
      point: "#7dd3fc",
      barPositive: "#38bdf8",
      barNegative: "#0ea5e9"
    };
  }

  return {
    line: "#4ade80",
    areaTop: "rgba(74, 222, 128, 0.28)",
    areaBottom: "rgba(74, 222, 128, 0.03)",
    point: "#86efac",
    barPositive: "#4ade80",
    barNegative: "#fb7185"
  };
}

function formatAxisCurrency(value) {
  const absoluteValue = Math.abs(value);
  if (absoluteValue >= 1000000) {
    return `${value < 0 ? "-" : ""}$${(absoluteValue / 1000000).toFixed(1)}m`;
  }
  if (absoluteValue >= 1000) {
    return `${value < 0 ? "-" : ""}$${(absoluteValue / 1000).toFixed(1)}k`;
  }
  return formatCurrency(value);
}

function parseChartWindow(value, pointCount) {
  if (!value || value === "all") {
    return "all";
  }

  const numericWindow = Number(value);
  if (!Number.isFinite(numericWindow) || numericWindow <= 0 || numericWindow >= pointCount) {
    return "all";
  }

  return numericWindow;
}

function visibleChartSeries(labels, values, windowSetting) {
  if (windowSetting === "all" || labels.length <= windowSetting) {
    return { labels, values };
  }

  const startIndex = labels.length - windowSetting;
  return {
    labels: labels.slice(startIndex),
    values: values.slice(startIndex)
  };
}

function updateChartButtons(shell) {
  const buttons = shell.querySelectorAll("[data-chart-range]");
  for (const button of buttons) {
    const isActive = button.dataset.chartRange === shell.dataset.chartWindow;
    button.classList.toggle("bg-emerald-400/15", isActive);
    button.classList.toggle("text-emerald-200", isActive);
    button.classList.toggle("border-emerald-300/20", isActive);
  }
}

function updateChartFrame(shell) {
  const frame = shell.querySelector("[data-chart-frame]");
  const chartNode = shell.querySelector(".analytics-chart");
  if (!frame || !chartNode) {
    return;
  }

  const compactHeight = Number(chartNode.dataset.chartCompactHeight || "16");
  frame.style.height = `${compactHeight}rem`;
}

function syncChartShellFromSource(targetShell, sourceShell, sourceChartNode) {
  const targetChartNode = targetShell.querySelector(".analytics-chart");
  if (!targetChartNode) {
    return;
  }

  targetShell.dataset.chartWindow = sourceShell.dataset.chartWindow || "all";
  targetShell.dataset.chartTitle = sourceShell.dataset.chartTitle || "Chart";
  targetChartNode.dataset.chartLabel = sourceChartNode.dataset.chartLabel || "Chart";
  targetChartNode.dataset.chartStyle = sourceChartNode.dataset.chartStyle || "profit";
  targetChartNode.dataset.chartLabels = sourceChartNode.dataset.chartLabels || "[]";
  targetChartNode.dataset.chartValues = sourceChartNode.dataset.chartValues || "[]";
  targetChartNode.dataset.chartCompactHeight =
    sourceChartNode.dataset.chartExpandedHeight ||
    sourceChartNode.dataset.chartCompactHeight ||
    "30";
}

function closeChartModal() {
  const modal = document.querySelector("[data-chart-modal]");
  if (!modal) {
    return;
  }

  modal.classList.add("hidden");
  document.body.classList.remove("overflow-hidden");
}

function openChartModal(sourceChartNode) {
  const sourceShell = sourceChartNode.closest("[data-chart-shell]");
  const modal = document.querySelector("[data-chart-modal]");
  const modalShell = document.querySelector("[data-chart-modal-shell]");
  const modalTitle = document.querySelector("[data-chart-modal-title]");
  if (!sourceShell || !modal || !modalShell || !modalTitle) {
    return;
  }

  modalTitle.textContent =
    sourceShell.dataset.chartTitle || sourceChartNode.dataset.chartLabel || "Chart";
  syncChartShellFromSource(modalShell, sourceShell, sourceChartNode);
  modal.classList.remove("hidden");
  document.body.classList.add("overflow-hidden");
  window.requestAnimationFrame(() => {
    setupAnalyticsCharts(modal);
  });
}

function setupChartModal() {
  const modal = document.querySelector("[data-chart-modal]");
  if (!modal || modal.dataset.ready === "true") {
    return;
  }

  const closeButtons = modal.querySelectorAll("[data-chart-modal-close]");
  for (const button of closeButtons) {
    button.addEventListener("click", closeChartModal);
  }

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeChartModal();
    }
  });

  modal.dataset.ready = "true";
}

function chartOption(chartNode, labels, values, options = {}) {
  const expanded = options.expanded === true;
  const chartStyle = chartNode.dataset.chartStyle || "profit";
  const palette = chartPalette(chartStyle);
  const isBarChart = chartStyle === "profit";
  const data = labels.map((label, index) => ({
    value: values[index],
    fullLabel: label
  }));
  const pointCount = data.length;
  const showSlider = pointCount > 12;
  const showSymbols = pointCount <= (expanded ? 120 : 40);

  return {
    backgroundColor: "transparent",
    animationDuration: 350,
    animationEasing: "cubicOut",
    grid: {
      top: 20,
      right: expanded ? 22 : 16,
      bottom: showSlider ? 70 : 34,
      left: 18,
      containLabel: true
    },
    tooltip: {
      trigger: "axis",
      backgroundColor: "rgba(2, 6, 23, 0.94)",
      borderColor: "rgba(148, 163, 184, 0.25)",
      borderWidth: 1,
      textStyle: {
        color: "#f8fafc",
        fontFamily: "Sora, system-ui, sans-serif"
      },
      axisPointer: {
        type: isBarChart ? "shadow" : "line",
        shadowStyle: isBarChart
          ? {
              color: "rgba(255, 255, 255, 0.05)"
            }
          : undefined,
        lineStyle: isBarChart
          ? undefined
          : {
              color: "rgba(255, 255, 255, 0.22)",
              width: 1
            }
      },
      formatter(parameters) {
        const point = parameters[0];
        if (!point) {
          return "";
        }

        const label = point.data.fullLabel || point.axisValueLabel;
        const valueColor = point.value >= 0 ? palette.barPositive : palette.barNegative;
        return `
          <div style="min-width: 180px;">
            <div style="font-size: 12px; color: rgba(226,232,240,0.7); margin-bottom: 6px;">${label}</div>
            <div style="font-size: 16px; font-weight: 700; color: ${valueColor};">${formatCurrency(point.value)}</div>
          </div>
        `;
      }
    },
    toolbox: expanded
      ? {
          right: 6,
          top: 0,
          iconStyle: {
            borderColor: "rgba(226, 232, 240, 0.75)"
          },
          emphasis: {
            iconStyle: {
              borderColor: palette.line
            }
          },
          feature: {
            dataZoom: {
              yAxisIndex: "none"
            },
            restore: {},
            saveAsImage: {
              name: "turbo-poker-tracker-chart"
            }
          }
        }
      : undefined,
    xAxis: {
      type: "category",
      boundaryGap: isBarChart,
      data: labels,
      axisLine: {
        lineStyle: {
          color: "rgba(148, 163, 184, 0.25)"
        }
      },
      axisTick: {
        show: false
      },
      axisLabel: {
        color: "rgba(226, 232, 240, 0.72)",
        hideOverlap: true,
        formatter(value) {
          return compactTimelineLabel(value);
        }
      }
    },
    yAxis: {
      type: "value",
      splitNumber: 4,
      axisLine: {
        show: false
      },
      axisTick: {
        show: false
      },
      axisLabel: {
        color: "rgba(226, 232, 240, 0.72)",
        formatter(value) {
          return formatAxisCurrency(value);
        }
      },
      splitLine: {
        lineStyle: {
          color: "rgba(255, 255, 255, 0.08)"
        }
      }
    },
    dataZoom: showSlider
      ? [
          {
            type: "inside",
            zoomOnMouseWheel: expanded,
            moveOnMouseMove: true,
            moveOnMouseWheel: true
          },
          {
            type: "slider",
            height: 24,
            bottom: 12,
            borderColor: "rgba(148, 163, 184, 0.16)",
            backgroundColor: "rgba(15, 23, 42, 0.65)",
            fillerColor: "rgba(74, 222, 128, 0.12)",
            brushSelect: false,
            handleStyle: {
              color: palette.line,
              borderColor: palette.line
            },
            textStyle: {
              color: "rgba(226, 232, 240, 0.65)"
            }
          }
        ]
      : [],
    series: [
      isBarChart
        ? {
            name: chartNode.dataset.chartLabel || "Chart",
            type: "bar",
            data,
            barMaxWidth: expanded ? 34 : 26,
            itemStyle: {
              borderRadius: [8, 8, 8, 8],
              color(params) {
                return params.value >= 0
                  ? palette.barPositive
                  : palette.barNegative;
              }
            },
            emphasis: {
              focus: "series",
              itemStyle: {
                shadowBlur: 16,
                shadowColor: "rgba(15, 23, 42, 0.35)"
              }
            },
            markLine:
              Math.min(...values) < 0 && Math.max(...values) > 0
                ? {
                    symbol: "none",
                    lineStyle: {
                      color: "rgba(248, 250, 252, 0.22)",
                      type: "dashed"
                    },
                    label: {
                      show: false
                    },
                    data: [{ yAxis: 0 }]
                  }
                : undefined
          }
        : {
            name: chartNode.dataset.chartLabel || "Chart",
            type: "line",
            data,
            showSymbol: showSymbols,
            symbol: "circle",
            symbolSize: expanded ? 7 : 6,
            sampling: pointCount > 150 ? "lttb" : undefined,
            smooth: false,
            lineStyle: {
              width: expanded ? 3.5 : 3,
              color: palette.line
            },
            itemStyle: {
              color: palette.point,
              borderColor: palette.line,
              borderWidth: 2
            },
            emphasis: {
              focus: "series",
              scale: true
            },
            areaStyle: {
              color: new window.echarts.graphic.LinearGradient(0, 0, 0, 1, [
                { offset: 0, color: palette.areaTop },
                { offset: 1, color: palette.areaBottom }
              ])
            },
            markLine:
              Math.min(...values) < 0 && Math.max(...values) > 0
                ? {
                    symbol: "none",
                    lineStyle: {
                      color: "rgba(248, 250, 252, 0.22)",
                      type: "dashed"
                    },
                    label: {
                      show: false
                    },
                    data: [{ yAxis: 0 }]
                  }
                : undefined
          }
    ]
  };
}

function ensureChartInstance(chartNode) {
  if (!window.echarts) {
    return null;
  }

  const existingInstance = chartInstances.get(chartNode);
  if (existingInstance) {
    return existingInstance;
  }

  const nextInstance = window.echarts.init(chartNode, "dark", {
    renderer: "canvas",
    useCoarsePointer: true
  });
  chartInstances.set(chartNode, nextInstance);
  return nextInstance;
}

function renderAnalyticsChart(chartNode) {
  const shell = chartNode.closest("[data-chart-shell]");
  if (!shell) {
    return;
  }

  const allLabels = JSON.parse(chartNode.dataset.chartLabels || "[]");
  const allValues = JSON.parse(chartNode.dataset.chartValues || "[]");
  if (!allLabels.length || !allValues.length) {
    return;
  }

  const windowSetting = parseChartWindow(shell.dataset.chartWindow, allLabels.length);
  const series = visibleChartSeries(allLabels, allValues, windowSetting);
  const labels = series.labels;
  const values = series.values;

  const status = shell.querySelector("[data-chart-status]");
  if (status) {
    if (windowSetting === "all") {
      status.textContent = `${allLabels.length} points shown`;
    } else {
      status.textContent = `Showing last ${labels.length} of ${allLabels.length}`;
    }
  }

  updateChartButtons(shell);
  updateChartFrame(shell);
  const chartInstance = ensureChartInstance(chartNode);
  if (!chartInstance) {
    return;
  }

  chartInstance.resize();
  chartInstance.setOption(
    chartOption(chartNode, labels, values, {
      expanded: shell.hasAttribute("data-chart-modal-shell")
    }),
    true
  );
}

function setupAnalyticsCharts(root = document) {
  const shells = root.querySelectorAll("[data-chart-shell]");
  for (const shell of shells) {
    const hiddenModal = shell.closest("[data-chart-modal].hidden");
    if (hiddenModal) {
      continue;
    }

    const chartNode = shell.querySelector(".analytics-chart");
    if (!chartNode) {
      continue;
    }

    const totalPoints = JSON.parse(chartNode.dataset.chartLabels || "[]").length;
    if (!shell.dataset.chartInitialized) {
      const initialWindow = parseChartWindow(shell.dataset.chartWindow, totalPoints);
      shell.dataset.chartWindow = String(initialWindow);

      const rangeButtons = shell.querySelectorAll("[data-chart-range]");
      for (const button of rangeButtons) {
        button.addEventListener("click", () => {
          shell.dataset.chartWindow = button.dataset.chartRange || "all";
          renderAnalyticsChart(chartNode);
        });
      }

      const expandButton = shell.querySelector("[data-chart-expand]");
      expandButton?.addEventListener("click", () => {
        openChartModal(chartNode);
      });

      shell.dataset.chartInitialized = "true";
    }

    renderAnalyticsChart(chartNode);
  }
}

function closeSessionCard(button) {
  const sessionId = button.dataset.sessionId;
  if (!sessionId) {
    return;
  }

  const details = document.getElementById(`session-details-${sessionId}`);
  const hint = button.querySelector("[data-session-hint]");
  if (details) {
    details.innerHTML = "";
  }
  if (hint) {
    hint.textContent = "Tap for details";
  }
  button.dataset.sessionState = "closed";
}

function setupSessionToggles(root = document) {
  const buttons = root.querySelectorAll("[data-session-toggle]");
  for (const button of buttons) {
    if (button.dataset.ready === "true") {
      continue;
    }

    button.addEventListener("click", () => {
      const sessionId = button.dataset.sessionId;
      const detailsUrl = button.dataset.sessionUrl;
      const details = sessionId
        ? document.getElementById(`session-details-${sessionId}`)
        : null;
      const hint = button.querySelector("[data-session-hint]");
      if (!sessionId || !details || !detailsUrl) {
        return;
      }

      if (button.dataset.sessionState === "open") {
        closeSessionCard(button);
        return;
      }

      const openButtons = document.querySelectorAll(
        '[data-session-toggle][data-session-state="open"]'
      );
      for (const openButton of openButtons) {
        if (openButton !== button) {
          closeSessionCard(openButton);
        }
      }

      if (window.htmx) {
        window.htmx.ajax("GET", detailsUrl, {
          target: `#session-details-${sessionId}`,
          swap: "innerHTML"
        });
      }

      if (hint) {
        hint.textContent = "Tap to collapse";
      }
      button.dataset.sessionState = "open";
    });

    button.dataset.ready = "true";
  }
}

document.addEventListener("DOMContentLoaded", () => {
  setupDateControls();
  setupProfitCalculator();
  setupChartModal();
  setupAnalyticsCharts();
  setupSessionToggles();
});

window.addEventListener("resize", () => {
  for (const chartNode of document.querySelectorAll(".analytics-chart")) {
    const chartInstance = chartInstances.get(chartNode);
    chartInstance?.resize();
  }
});

document.body.addEventListener("htmx:afterSwap", (event) => {
  setupDateControls(event.target);
  setupProfitCalculator(event.target);
  setupAnalyticsCharts(event.target);
  setupSessionToggles(event.target);
});
