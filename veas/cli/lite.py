"""Fast single-turn CLI entrypoint for rapid cuts, sync, and captioning (veas-lite)."""

from pathlib import Path

import click

from veas import __version__
from veas.utils.paths import sanitize_ffmpeg_filter_path


@click.group()
@click.version_option(version=__version__, prog_name="veas-lite")
def cli():
    """Video Editor Agent System (VEAS-Lite) - Fast Single-Turn Video Operations."""
    pass


@cli.command()
@click.option("--in", "in_point", type=float, required=True, help="In-point in seconds")
@click.option("--out", "out_point", type=float, required=True, help="Out-point in seconds")
@click.option("--output", "-o", type=click.Path(), default=None, help="Output file path")
@click.argument("input_file", type=click.Path(exists=False))
def cut(in_point: float, out_point: float, output: str, input_file: str):
    """Losslessly cut video segment between in-point and out-point."""
    in_p = Path(input_file)
    out_p = Path(output) if output else in_p.with_name(f"{in_p.stem}_cut{in_p.suffix}")

    cmd = [
        "ffmpeg",
        "-ss",
        f"{in_point:.3f}",
        "-to",
        f"{out_point:.3f}",
        "-i",
        str(in_p),
        "-c",
        "copy",
        str(out_p),
    ]
    click.echo("Compiled lossless cut command:")
    click.echo(" ".join(cmd))


@cli.command()
@click.argument("video_file", type=click.Path(exists=False))
@click.argument("audio_file", type=click.Path(exists=False))
@click.option("--output", "-o", type=click.Path(), default=None, help="Output file path")
def sync(video_file: str, audio_file: str, output: str):
    """Synchronize external high-quality audio with camera video."""
    v_path = Path(video_file)
    a_path = Path(audio_file)
    out_p = Path(output) if output else v_path.with_name(f"{v_path.stem}_synced{v_path.suffix}")

    # Display calculated alignment instruction
    click.echo(f"Synchronizing {v_path} with {a_path}...")
    cmd = [
        "ffmpeg",
        "-i",
        str(v_path),
        "-i",
        str(a_path),
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "320k",
        str(out_p),
    ]
    click.echo("Compiled sync replacement command:")
    click.echo(" ".join(cmd))


@cli.command()
@click.argument("video_file", type=click.Path(exists=False))
@click.argument("transcript_file", type=click.Path(exists=False))
@click.option("--output", "-o", type=click.Path(), default=None, help="Output file path")
@click.option(
    "--fonts-dir", type=click.Path(), default=None, help="Optional fonts directory for libass"
)
def caption(video_file: str, transcript_file: str, output: str, fonts_dir: str | None):
    """Burn styled captions from transcript onto video."""
    v_path = Path(video_file)
    t_path = Path(transcript_file)
    out_p = Path(output) if output else v_path.with_name(f"{v_path.stem}_captioned{v_path.suffix}")

    escaped_sub = sanitize_ffmpeg_filter_path(t_path)
    sub_filter = f"subtitles={escaped_sub}"
    if fonts_dir:
        escaped_fonts = sanitize_ffmpeg_filter_path(fonts_dir)
        sub_filter = f"{sub_filter}:fontsdir={escaped_fonts}"
    cmd = [
        "ffmpeg",
        "-i",
        str(v_path),
        "-vf",
        sub_filter,
        "-c:a",
        "copy",
        str(out_p),
    ]
    click.echo("Compiled caption burn command:")
    click.echo(" ".join(cmd))


@cli.command()
@click.argument("voice_file", type=click.Path(exists=False))
@click.argument("music_file", type=click.Path(exists=False))
@click.option("--output", "-o", type=click.Path(), default=None, help="Output file path")
def duck(voice_file: str, music_file: str, output: str):
    """Mix speech and music with dynamic sidechain ducking."""
    v_path = Path(voice_file)
    m_path = Path(music_file)
    out_p = Path(output) if output else Path("dist/ducked_mix.wav")

    filter_expr = (
        "[1:a]volume=-18dB[m_att]; "
        "[m_att][0:a]sidechaincompress=threshold=0.125:ratio=4:attack=50:release=350:makeup=1[m_duck]; "
        "[0:a][m_duck]amix=inputs=2:duration=first[a_out]"
    )
    cmd = [
        "ffmpeg",
        "-i",
        str(v_path),
        "-i",
        str(m_path),
        "-filter_complex",
        filter_expr,
        "-map",
        "[a_out]",
        str(out_p),
    ]
    click.echo("Compiled ducking command:")
    click.echo(" ".join(cmd))


def main():
    cli()


if __name__ == "__main__":
    main()
