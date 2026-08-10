from myl_meta.ingest.progress import Progress, format_duration, format_progress


def test_eta_is_unknown_before_anything_finishes():
    """Sin una sola unidad procesada no hay ritmo del cual extrapolar, y
    inventar un numero seria peor que no mostrarlo."""
    assert Progress(done=0, total=43, rows=0, elapsed_seconds=5.0).eta_seconds is None


def test_eta_extrapolates_from_the_observed_rate():
    # 10 de 40 en 100 segundos: quedan 30, o sea 300 segundos mas.
    progress = Progress(done=10, total=40, rows=0, elapsed_seconds=100.0)
    assert progress.eta_seconds == 300.0


def test_eta_is_unknown_once_everything_is_done():
    assert Progress(done=40, total=40, rows=0, elapsed_seconds=100.0).eta_seconds is None


def test_eta_is_unknown_when_the_total_is_unknown():
    assert Progress(done=5, total=0, rows=0, elapsed_seconds=10.0).eta_seconds is None


def test_duration_under_a_minute_shows_seconds():
    assert format_duration(45) == "45s"


def test_duration_under_an_hour_shows_minutes_and_seconds():
    assert format_duration(8 * 60 + 21) == "08m21s"


def test_duration_over_an_hour_shows_hours_and_minutes():
    assert format_duration(3 * 3600 + 25 * 60 + 9) == "3h25m"


def test_line_carries_the_numbers_that_matter():
    line = format_progress(
        Progress(done=1200, total=4318, rows=28500, elapsed_seconds=501.0, batch=12, batches=43)
    )
    assert "12/43" in line
    assert "1200/4318" in line
    assert "28500" in line
    assert "08m21s" in line
    assert "ETA" in line


def test_line_omits_the_eta_when_it_cannot_be_known():
    line = format_progress(Progress(done=0, total=43, rows=0, elapsed_seconds=2.0))
    assert "ETA" not in line


def test_line_omits_the_batch_counter_when_there_are_no_batches():
    """sync_standings avanza torneo por torneo, sin lotes."""
    line = format_progress(Progress(done=50, total=4318, rows=900, elapsed_seconds=60.0))
    assert "lote" not in line
    assert "50/4318" in line


def test_row_label_is_configurable():
    line = format_progress(
        Progress(done=50, total=100, rows=900, elapsed_seconds=60.0), rows_label="standings"
    )
    assert "standings" in line
