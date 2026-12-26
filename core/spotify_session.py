"""Inspect the active Windows Spotify session without polling the Web API."""
import asyncio
import time


async def _desktop(action,known):
    from winsdk.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as Manager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status)
    from winsdk.windows.storage.streams import DataReader
    manager=await Manager.request_async()
    session=next((s for s in manager.get_sessions()
                  if "spotify" in s.source_app_user_model_id.casefold()),None)
    if not session:
        return None
    if action!="now_playing":
        command={"resume":"play","pause":"pause","next":"skip_next","previous":"skip_previous","stop":"stop"}[action]
        try:
            ok=await getattr(session,"try_"+command+"_async")()
        except OSError:
            if action!="stop":
                raise
            ok=False
        if not ok and action=="stop":
            ok=await session.try_pause_async()
        if not ok:
            return "Comando non disponibile su questo dispositivo."
        await asyncio.sleep(.2)
    item=await session.try_get_media_properties_async()
    timeline=session.get_timeline_properties()
    playing=session.get_playback_info().playback_status==Status.PLAYING
    duration=timeline.end_time.total_seconds()
    position=timeline.position.total_seconds()
    if playing:
        try:
            elapsed=time.time()-timeline.last_updated_time.timestamp()
            if 0<=elapsed<=duration:
                position+=elapsed
        except (ValueError,OverflowError,OSError):
            pass
    result=dict(title=item.title or "Spotify",artist=item.artist or "",playing=playing,position=position,
                duration=duration,stamp=time.monotonic(),key=(item.title,item.album_title,item.artist))
    if item.thumbnail and known!=result["key"]:
        try:
            stream=await item.thumbnail.open_read_async()
            if 0<stream.size<=2*1024**2:
                reader=DataReader(stream.get_input_stream_at(0))
                buf=bytearray(await reader.load_async(stream.size))
                reader.read_bytes(buf)
                result["cover"]=bytes(buf)
        except Exception:
            pass
    return result


def control(action,known,module):
    try:
        result=asyncio.run(asyncio.wait_for(_desktop(action,known),4))
        if result is not None:
            return result
    except ImportError:
        # Without the Windows SDK the configured Web API is still usable.
        pass
    except Exception:
        if action!="now_playing":
            return "Spotify non risponde. Riprova."
    if action=="now_playing":
        return module.playback_info(known)
    return module.run({"action":"pause" if action=="stop" else action})
