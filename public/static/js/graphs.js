/*
 * Wayfinding Performance Dashboard
 *
 * The backend (/data) sends one record per GPS waypoint. Every field summed
 * here is a per-record increment (segKm, dtSec, stopStart, panDelta,
 * zoomDelta), so the totals stay correct when charts are filtered by
 * participant or by a time window.
 */
(function () {
  "use strict";

  var HEADING_CLASSES = [
    { range: "0 - 90", label: "0–90° (north-east)", color: "#DAF7A6" },
    { range: "90 - 180", label: "90–180° (south-east)", color: "#FFC300" },
    { range: "180 - 270", label: "180–270° (south-west)", color: "#FF5733" },
    { range: "270 - 360", label: "270–360° (north-west)", color: "#C70039" }
  ];
  var HEADING_COLOR = {};
  HEADING_CLASSES.forEach(function (c) { HEADING_COLOR[c.range] = c.color; });

  var fmt2 = d3.format(",.2f");
  var fmtCount = d3.format(",.1~f");
  var fmtTime = d3.timeFormat("%H:%M:%S");

  d3.json("/data")
    .then(makeGraphs)
    .catch(function (error) {
      console.error("Error loading data:", error);
      var box = document.getElementById("load-error");
      box.textContent = "Could not load the dashboard data: " + (error && error.message ? error.message : error);
      box.hidden = false;
    });

  function makeGraphs(records) {
    if (!Array.isArray(records) || records.length === 0) {
      throw new Error("the server returned no records");
    }

    records.forEach(function (d) {
      d.time = d3.isoParse(d.timestamp);
    });

    dc.config.defaultColors(d3.schemeTableau10);
    var ndx = crossfilter(records);
    var participants = Array.from(new Set(records.map(function (d) { return d.participant; }))).sort();
    var participantColor = d3.scaleOrdinal().domain(participants).range(d3.schemeTableau10);

    // ---- Per-participant totals (all additive, so add and remove mirror each other)
    function reduceAdd(p, v) {
      p.count += 1;
      p.routeKm += v.segKm;
      p.durationSec += v.dtSec;
      p.stops += v.stopStart;
      p.pans += v.panDelta;
      p.zooms += v.zoomDelta;
      return p;
    }
    function reduceRemove(p, v) {
      p.count -= 1;
      p.routeKm -= v.segKm;
      p.durationSec -= v.dtSec;
      p.stops -= v.stopStart;
      p.pans -= v.panDelta;
      p.zooms -= v.zoomDelta;
      return p;
    }
    function reduceInit() {
      return { count: 0, routeKm: 0, durationSec: 0, stops: 0, pans: 0, zooms: 0 };
    }
    // Floating-point sums can drift slightly below zero after many add/remove cycles.
    function clean(x) { return Math.abs(x) < 1e-9 ? 0 : x; }

    var metrics = {
      routeKm: function (v) { return clean(v.routeKm); },
      durationMin: function (v) { return clean(v.durationSec) / 60; },
      avgSpeedKmh: function (v) { return v.durationSec > 0 ? clean(v.routeKm) / (v.durationSec / 3600) : 0; },
      stops: function (v) { return Math.round(v.stops); },
      pans: function (v) { return clean(v.pans); },
      zooms: function (v) { return clean(v.zooms); }
    };

    // ---- Speed over time: one line per participant
    var timeDim = ndx.dimension(function (d) { return d.time; });
    var speedGroup = timeDim.group().reduce(
      function (p, v) {
        p.count += 1;
        p.participant = v.participant;
        if (v.speed !== null) { p.sum += v.speed; p.n += 1; }
        return p;
      },
      function (p, v) {
        p.count -= 1;
        if (v.speed !== null) { p.sum -= v.speed; p.n -= 1; }
        return p;
      },
      function () { return { count: 0, sum: 0, n: 0, participant: null }; }
    );
    function speedSeries(name) {
      // Only this participant's points that still have a valid speed after filtering.
      return {
        all: function () {
          return speedGroup.all().filter(function (d) {
            return d.value.participant === name && d.value.n > 0;
          });
        }
      };
    }

    var minDate = timeDim.bottom(1)[0].time;
    var maxDate = timeDim.top(1)[0].time;

    var timeChart = new dc.CompositeChart("#time-chart");
    timeChart
      .height(300)
      .margins({ top: 10, right: 20, bottom: 40, left: 45 })
      .dimension(timeDim)
      .x(d3.scaleTime().domain([minDate, maxDate]))
      .elasticY(true)
      .brushOn(true)
      .renderHorizontalGridLines(true)
      .xAxisLabel("Time")
      .yAxisLabel("Speed (m/s)")
      .transitionDuration(300)
      .shareTitle(false)
      .legend(new dc.Legend().x(55).y(5).itemHeight(12).gap(4).horizontal(true).autoItemWidth(true))
      .compose(participants.map(function (name) {
        return new dc.LineChart(timeChart)
          .dimension(timeDim)
          .group(speedSeries(name), name)
          .valueAccessor(function (d) { return d.value.sum / d.value.n; })
          .colors(participantColor(name))
          .title(function (d) {
            return name + "\n" + fmtTime(d.key) + "\n" + fmt2(d.value.sum / d.value.n) + " m/s";
          });
      }));
    timeChart.yAxis().ticks(4);
    timeChart.xAxis().ticks(6).tickFormat(d3.timeFormat("%H:%M"));

    // ---- Row charts, each on its own participant dimension so clicking one
    //      filters the others while keeping its own bars visible.
    function participantRowChart(selector, metric, unit, labelFormat) {
      var dim = ndx.dimension(function (d) { return d.participant; });
      var group = dim.group().reduce(reduceAdd, reduceRemove, reduceInit);
      var chart = new dc.RowChart(selector);
      chart
        .height(180)
        .margins({ top: 5, right: 15, bottom: 25, left: 10 })
        .dimension(dim)
        .group(group)
        .valueAccessor(function (d) { return metric(d.value); })
        .ordering(function (d) { return d.key; })
        .colorAccessor(function (d) { return d.key; })
        .colors(participantColor)
        .elasticX(true)
        .label(function (d) { return d.key + ": " + labelFormat(metric(d.value)); })
        .title(function (d) { return d.key + ": " + fmt2(metric(d.value)) + " " + unit; })
        .transitionDuration(300);
      chart.xAxis().ticks(4);
      return chart;
    }

    var fmt1 = d3.format(",.1f");
    var routelengthChart = participantRowChart("#routelength-row-chart", metrics.routeKm, "km", fmt2);
    var durationChart = participantRowChart("#duration-row-chart", metrics.durationMin, "min", fmt1);
    var avgSpeedChart = participantRowChart("#avgSpeed-row-chart", metrics.avgSpeedKmh, "km/h", fmt1);
    var stopsChart = participantRowChart("#stops-row-chart", metrics.stops, "stops", d3.format("d"));

    // ---- Summary table: its own dimension, so it follows every chart's filter.
    var tableGroup = ndx.dimension(function (d) { return d.participant; })
      .group().reduce(reduceAdd, reduceRemove, reduceInit);

    function renderTable() {
      var rows = tableGroup.all().filter(function (d) { return d.value.count > 0; });
      var tr = d3.select("#data-table tbody").selectAll("tr")
        .data(rows, function (d) { return d.key; })
        .join("tr");
      tr.selectAll("td")
        .data(function (d) {
          var v = d.value;
          return [
            d.key,
            fmt2(metrics.routeKm(v)),
            fmt2(metrics.durationMin(v)),
            fmt2(metrics.avgSpeedKmh(v)),
            metrics.stops(v),
            fmtCount(metrics.pans(v)),
            fmtCount(metrics.zooms(v))
          ];
        })
        .join("td")
        .text(function (d) { return d; });
    }

    // ---- Map
    var map = L.map("map", { preferCanvas: true });
    var bounds = L.latLngBounds(records.map(function (d) { return [d.latitude, d.longitude]; }));
    map.fitBounds(bounds.pad(0.05));

    var osm = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; <a href='https://www.openstreetmap.org/copyright'>OpenStreetMap</a> contributors",
      maxZoom: 19
    }).addTo(map);
    var imagery = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      attribution: "Tiles &copy; Esri &mdash; Source: Esri, i-cubed, USDA, USGS, AEX, GeoEye, Getmapping, Aerogrid, IGN, IGP, UPR-EGP, and the GIS User Community",
      maxZoom: 18
    });
    var darkGrayCanvas = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}", {
      attribution: "Tiles &copy; Esri &mdash; Esri, HERE, DeLorme, MapmyIndia, OpenStreetMap contributors, and the GIS user community",
      maxZoom: 16
    });

    // leaflet.heat's maxZoom sets where points reach full intensity. Leaflet's
    // layer control reads options.maxZoom as "hide above this zoom" and would
    // grey out the checkbox, so the heat layer sits inside a layer group.
    var heat = L.heatLayer([], { radius: 10, blur: 20, maxZoom: 2 });
    var heatLayer = L.layerGroup([heat]);
    var pointLayer = L.layerGroup();
    var clusterLayer = L.markerClusterGroup();

    var HEAT = "Heatmap";
    var POINTS = "Point Layer (Heading Range)";
    var STOPS = "Cluster Layer (Stops)";
    var overlays = {};
    overlays[HEAT] = heatLayer;
    overlays[POINTS] = pointLayer;
    overlays[STOPS] = clusterLayer;

    L.control.layers(
      { "OpenStreetMap": osm, "Imagery": imagery, "Dark Gray Canvas": darkGrayCanvas },
      overlays,
      { collapsed: false }
    ).addTo(map);

    var legend = L.control({ position: "bottomleft" });
    legend.onAdd = function () {
      var div = L.DomUtil.create("div", "info legend");
      var html = "<h4>Direction heading</h4>";
      HEADING_CLASSES.forEach(function (c) {
        html += "<div class='legend-row'><span class='legend-swatch' style='background:" + c.color + "'></span>" + c.label + "</div>";
      });
      div.innerHTML = html;
      return div;
    };

    // A dimension used only to read the currently filtered records. It is
    // created once and never filtered, so it sees every chart's filter.
    var allDim = ndx.dimension(function (d) { return d.time; });
    function filteredRecords() { return allDim.top(Infinity); }

    function updateHeatLayer(rows) {
      heat.setLatLngs(rows.map(function (d) { return [d.latitude, d.longitude, 1]; }));
    }
    function updatePointLayer(rows) {
      pointLayer.clearLayers();
      rows.forEach(function (d) {
        var color = HEADING_COLOR[d.headingRange];
        if (!color) { return; } // no valid heading for this fix
        L.circleMarker([d.latitude, d.longitude], {
          color: color, fillColor: color, radius: 5, weight: 1, fillOpacity: 0.8
        }).bindTooltip(d.participant + " · " + Math.round(d.heading) + "°").addTo(pointLayer);
      });
    }
    function updateClusterLayer(rows) {
      clusterLayer.clearLayers();
      var markers = rows.filter(function (d) { return d.stopStart === 1; }).map(function (d) {
        return L.circleMarker([d.latitude, d.longitude], {
          color: participantColor(d.participant), radius: 6, fillOpacity: 0.8
        }).bindPopup(d.participant + "<br>Stopped " + Math.round(d.stopDurationSec) + " s at " + fmtTime(d.time));
      });
      clusterLayer.addLayers(markers);
    }

    function updateMap() {
      var rows = filteredRecords();
      if (map.hasLayer(heatLayer)) { updateHeatLayer(rows); }
      if (map.hasLayer(pointLayer)) { updatePointLayer(rows); }
      if (map.hasLayer(clusterLayer)) { updateClusterLayer(rows); }
    }

    map.on("overlayadd", function (e) {
      var rows = filteredRecords();
      if (e.name === HEAT) {
        updateHeatLayer(rows);
      } else if (e.name === POINTS) {
        updatePointLayer(rows);
        legend.addTo(map);
      } else if (e.name === STOPS) {
        updateClusterLayer(rows);
      }
    });
    map.on("overlayremove", function (e) {
      if (e.name === POINTS) {
        pointLayer.clearLayers();
        map.removeControl(legend);
      } else if (e.name === STOPS) {
        clusterLayer.clearLayers();
      }
    });

    // ---- Keep the map and table in step with every chart's filters
    function onFiltered() {
      renderTable();
      updateMap();
    }
    [timeChart, routelengthChart, durationChart, avgSpeedChart, stopsChart].forEach(function (chart) {
      chart.on("filtered", onFiltered);
    });

    document.getElementById("reset-filters").addEventListener("click", function (e) {
      e.preventDefault();
      dc.filterAll();
      dc.redrawAll();
      onFiltered();
    });

    var resizeTimer = null;
    window.addEventListener("resize", function () {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(function () {
        // A composite chart sizes its line charts only when they are composed.
        timeChart.children().forEach(function (child) { child.width(timeChart.width()); });
        dc.renderAll();
        map.invalidateSize();
      }, 200);
    });

    dc.renderAll();
    onFiltered();
  }
})();
