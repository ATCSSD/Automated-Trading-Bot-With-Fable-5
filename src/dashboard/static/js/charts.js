/**
 * Fable 5 Trading Bot — Dashboard Charts (Plotly.js)
 */

const CHART_THEME = {
    paper_bgcolor: 'transparent',
    plot_bgcolor: 'transparent',
    font: {
        family: 'Inter, sans-serif',
        color: '#94a3b8',
        size: 12,
    },
    xaxis: {
        gridcolor: 'rgba(255,255,255,0.04)',
        linecolor: 'rgba(255,255,255,0.06)',
        tickfont: { size: 10, color: '#64748b' },
        zeroline: false,
    },
    yaxis: {
        gridcolor: 'rgba(255,255,255,0.04)',
        linecolor: 'rgba(255,255,255,0.06)',
        tickfont: { size: 10, color: '#64748b' },
        zeroline: false,
        tickprefix: '$',
    },
    margin: { l: 60, r: 20, t: 20, b: 40 },
    hoverlabel: {
        bgcolor: '#1e293b',
        bordercolor: 'rgba(59,130,246,0.3)',
        font: { color: '#f1f5f9', size: 12 },
    },
};

const CHART_CONFIG = {
    displayModeBar: false,
    responsive: true,
};

/**
 * Render an equity curve chart.
 */
function renderEquityChart(containerId, dates, values) {
    const container = document.getElementById(containerId);
    if (!container) return;

    const startValue = values[0] || 100000;
    const currentValue = values[values.length - 1] || 100000;
    const isPositive = currentValue >= startValue;

    const lineColor = isPositive ? '#10b981' : '#ef4444';
    const fillColor = isPositive
        ? 'rgba(16, 185, 129, 0.08)'
        : 'rgba(239, 68, 68, 0.08)';

    const trace = {
        x: dates,
        y: values,
        type: 'scatter',
        mode: 'lines',
        fill: 'tozeroy',
        fillcolor: fillColor,
        line: {
            color: lineColor,
            width: 2,
            shape: 'spline',
            smoothing: 1.3,
        },
        hovertemplate: '<b>%{x}</b><br>Value: $%{y:,.2f}<extra></extra>',
    };

    // Add starting reference line
    const referenceLine = {
        x: dates,
        y: Array(dates.length).fill(startValue),
        type: 'scatter',
        mode: 'lines',
        line: {
            color: 'rgba(255,255,255,0.1)',
            width: 1,
            dash: 'dot',
        },
        hoverinfo: 'skip',
        showlegend: false,
    };

    const layout = {
        ...CHART_THEME,
        showlegend: false,
        yaxis: {
            ...CHART_THEME.yaxis,
            range: [
                Math.min(...values) * 0.995,
                Math.max(...values) * 1.005,
            ],
        },
    };

    Plotly.newPlot(containerId, [trace, referenceLine], layout, CHART_CONFIG);
}

/**
 * Render a backtest comparison chart.
 */
function renderBacktestChart(containerId, equityCurve) {
    const container = document.getElementById(containerId);
    if (!container || !equityCurve || equityCurve.length === 0) return;

    const dates = equityCurve.map(d => d.date);
    const values = equityCurve.map(d => d.equity);

    renderEquityChart(containerId, dates, values);
}

/**
 * Render a signal distribution pie chart.
 */
function renderSignalDistribution(containerId, buyCount, sellCount, holdCount) {
    const container = document.getElementById(containerId);
    if (!container) return;

    const trace = {
        values: [buyCount, sellCount, holdCount],
        labels: ['BUY', 'SELL', 'HOLD'],
        type: 'pie',
        hole: 0.5,
        marker: {
            colors: ['#10b981', '#ef4444', '#f59e0b'],
            line: { color: '#0a0e17', width: 2 },
        },
        textfont: { color: '#f1f5f9', size: 12 },
        hovertemplate: '<b>%{label}</b><br>Count: %{value}<br>Percentage: %{percent}<extra></extra>',
    };

    const layout = {
        ...CHART_THEME,
        showlegend: true,
        legend: {
            font: { color: '#94a3b8', size: 11 },
            orientation: 'h',
            y: -0.1,
        },
    };

    Plotly.newPlot(containerId, [trace], layout, CHART_CONFIG);
}
