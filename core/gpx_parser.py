import gpxpy

EXTENSION_FIELDS = ("hr", "atemp")


def parse_gpx_file(file_path):

    with open(file_path, 'r', encoding='utf-8') as f:
        gpx = gpxpy.parse(f)

    points = []
    for track in gpx.tracks:
        for segment in track.segments:
            for point in segment.points:
                data = {
                    "lat": point.latitude,
                    "lon": point.longitude,
                    "time": point.time,
                    "ele": point.elevation,
                }
                for extension in point.extensions:
                    for element in extension.iter():
                        tag = element.tag.split("}")[-1]
                        if tag in EXTENSION_FIELDS and element.text:
                            data[tag] = float(element.text)
                points.append(data)

    return points


def trim_gpx_file(src_path, dst_path, start_time, end_time):
    with open(src_path, 'r', encoding='utf-8') as f:
        gpx = gpxpy.parse(f)

    for track in gpx.tracks:
        for segment in track.segments:
            segment.points = [p for p in segment.points
                              if p.time is not None and start_time <= p.time <= end_time]
        track.segments = [s for s in track.segments if s.points]
    gpx.tracks = [t for t in gpx.tracks if t.segments]

    with open(dst_path, 'w', encoding='utf-8') as f:
        f.write(gpx.to_xml())