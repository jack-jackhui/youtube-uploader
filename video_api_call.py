# video_api_call.py

import requests
import os
import re
import time
import json
import random
from pathlib import Path
import unidecode
def generate_video_script(api_key, api_host, video_subject, video_language='en', paragraph_number=1):
    api_url = f'{api_host}/api/v1/scripts'
    #print("Access Token is", access_token)
    headers = {'X-API-Key': api_key}
    payload = {
        "video_subject": video_subject,
        "video_language": video_language,
        "paragraph_number": paragraph_number
    }
    response = requests.post(api_url, headers=headers, json=payload)

    if response.status_code == 200:
        data = response.json().get('data')
        if data:
            video_script = data.get('video_script')
            return video_script
        else:
            raise Exception("No data available in the response.")
    else:
        raise Exception(f"Error: {response.status_code} - {response.json().get('message')}")


def generate_video_terms(api_key, api_host, video_subject, video_script, amount, video_language='en'):
    api_url = f'{api_host}/api/v1/terms'
    headers = {'X-API-Key': api_key}
    payload = {
        "video_subject": video_subject,
        "video_language": video_script,
        "amount": amount,
        "video_language": video_language
    }
    response = requests.post(api_url, headers=headers, json=payload)
    if response.status_code == 200:
        data = response.json().get('data')
        if data:
            video_terms = data.get('video_terms')
            return video_terms
        else:
            raise Exception("No data available in the response.")
    else:
        raise Exception(f"Error: {response.status_code} - {response.json().get('message')}")



def _select_approved_bgm():
    """Return an approved server-side BGM path for ai-video-api custom BGM."""
    if os.getenv("APPROVED_BGM_ENABLED", "true").lower() == "false":
        return ""

    explicit_file = os.getenv("APPROVED_BGM_FILE", "").strip()
    if explicit_file:
        return explicit_file

    manifest_path = Path(os.getenv("APPROVED_BGM_MANIFEST", "assets/music/approved/manifest.json"))
    try:
        manifest = json.loads(manifest_path.read_text())
        tracks = [track for track in manifest.get("tracks", []) if track.get("file")]
        if tracks:
            track = random.choice(tracks)
            print(f"[BGM] Using approved local API BGM: {track.get('id', track['file'])}")
            return track["file"]
    except Exception as exc:
        print(f"[BGM] Approved BGM manifest unavailable: {exc}")

    return ""

# Transient upstream failures worth retrying: Cloudflare 52x, gateway errors,
# and connection-level problems. A 4xx is a client error and is not retried.
_RETRYABLE_POST_STATUSES = {500, 502, 503, 504, 520, 521, 522, 523, 524}
POST_RETRY_ATTEMPTS = int(os.getenv("VIDEO_API_POST_RETRIES", "3"))
POST_RETRY_BACKOFF_SECONDS = int(os.getenv("VIDEO_API_RETRY_BACKOFF", "30"))

# Status polling is a liveness check, not a deadline. The worker can be
# single threaded while rendering, so allow a long read and retry rather
# than declaring the task dead on one slow response.
POLL_READ_TIMEOUT = int(os.getenv("VIDEO_API_POLL_TIMEOUT", "120"))
POLL_FAILURE_BACKOFF_SECONDS = int(os.getenv("VIDEO_API_POLL_BACKOFF", "15"))
POLL_MAX_CONSECUTIVE_FAILURES = int(os.getenv("VIDEO_API_POLL_MAX_FAILURES", "20"))


def _post_with_retry(api_url, headers, payload):
    """POST with bounded retries for transient upstream errors.

    Returns the final response. Raises nothing for retryable statuses; the
    caller inspects status_code so behaviour stays explicit.
    """
    last_exc = None
    for attempt in range(1, POST_RETRY_ATTEMPTS + 1):
        try:
            response = requests.post(api_url, headers=headers, json=payload, timeout=60)
            if response.status_code not in _RETRYABLE_POST_STATUSES:
                return response
            print(
                f"[VideoAPI] POST attempt {attempt}/{POST_RETRY_ATTEMPTS} returned "
                f"{response.status_code}; retrying in {POST_RETRY_BACKOFF_SECONDS}s"
            )
        except requests.exceptions.RequestException as exc:
            last_exc = exc
            print(
                f"[VideoAPI] POST attempt {attempt}/{POST_RETRY_ATTEMPTS} failed "
                f"({type(exc).__name__}: {exc}); retrying in {POST_RETRY_BACKOFF_SECONDS}s"
            )
        if attempt < POST_RETRY_ATTEMPTS:
            time.sleep(POST_RETRY_BACKOFF_SECONDS)

    if last_exc is not None:
        raise last_exc
    # Every attempt returned a retryable status; hand the last response back so
    # raise_for_status() reports the real upstream code.
    return response


def generate_video(api_key, api_host, video_subject, video_script, video_terms, voice_name, video_aspect="9:16",
                   video_concat_mode="random", video_clip_duration=5, video_count=1, video_language="",
                   voice_volume=1, bgm_type=None, bgm_file="", bgm_volume=None,
                   subtitle_enabled=True, subtitle_position="bottom", font_name="STHeitiMedium.ttc",
                   text_fore_color="#FFFFFF", text_background_color="transparent", font_size=60,
                   stroke_color="#000000", stroke_width=1.5, n_threads=2, paragraph_number=1,
                   include_default_ending=True):
    api_url = f'{api_host}/api/v1/videos'
    headers = {'X-API-Key': api_key}
    if bgm_type is None:
        # YouTube Shorts >=60s can be globally blocked when random third-party BGM is detected.
        # Use our approved ai-video-api local music library by default.
        approved_bgm_file = _select_approved_bgm()
        if approved_bgm_file:
            bgm_type = os.getenv("APPROVED_BGM_TYPE", "custom")
            bgm_file = approved_bgm_file
        else:
            # Explicit opt-in only for upstream random music; not recommended for YouTube.
            bgm_type = os.getenv("VIDEO_BGM_TYPE", "")
    if bgm_volume is None:
        bgm_volume = float(os.getenv("APPROVED_BGM_VOLUME", os.getenv("VIDEO_BGM_VOLUME", "0.12" if bgm_file else "0")))
    payload = {
        "video_subject": video_subject,
        "video_script": video_script,
        "video_terms": video_terms,
        "video_aspect": video_aspect,
        "video_concat_mode": video_concat_mode,
        "video_clip_duration": video_clip_duration,
        "video_count": video_count,
        "video_language": video_language,
        "voice_name": voice_name,
        "voice_volume": voice_volume,
        "bgm_type": bgm_type,
        "bgm_file": bgm_file,
        "bgm_volume": bgm_volume,
        "subtitle_enabled": subtitle_enabled,
        "subtitle_position": subtitle_position,
        "font_name": font_name,
        "text_fore_color": text_fore_color,
        "text_background_color": text_background_color,
        "font_size": font_size,
        "stroke_color": stroke_color,
        "stroke_width": stroke_width,
        "n_threads": n_threads,
        "paragraph_number": paragraph_number,
        "include_default_ending": include_default_ending
    }
    try:
        # Retry 5xx/transport failures. A Cloudflare 522 on the origin used to
        # abort the whole nightly run; a short backoff usually clears it.
        response = _post_with_retry(api_url, headers, payload)
        response.raise_for_status()
        task_id = response.json()['data']['task_id']
        download_url = f"{api_host}/tasks/{task_id}/final-1.mp4"
        converted_video_url = f"{api_host}/tasks/{task_id}/final-1_converted.mp4"

        # Return the appropriate video URLs
        return {
            "original": download_url,
            "converted": converted_video_url
        }
    except requests.exceptions.HTTPError as err:
        # Handles HTTP errors that raise_for_status might throw
        print(f"HTTP error occurred: {err} - Status code: {response.status_code}")
        print(response.text)
    except Exception as e:
        # Handles any other exceptions
        print(f"An error occurred: {e}")

def check_task_status(api_key, api_url, task_id):
    """
    Polls the task status endpoint until the video generation task is complete.

    Args:
    access_token (str): API access token for authorization.
    api_url (str): Base URL of the API.
    task_id (str): ID of the task to check status for.

    Returns:
    bool: True if the task is completed successfully, False otherwise.
    """
    status_url = f"{api_url}/api/v1/tasks/{task_id}"
    headers = {'X-API-Key': api_key}

    consecutive_failures = 0
    try:
        while True:
            # A status poll must tolerate a slow or briefly stalled worker.
            # MoneyPrinterTurbo is single threaded while rendering and may not
            # service this endpoint quickly; a short timeout here previously
            # killed multi-hour runs. Treat a timeout as "not ready yet".
            try:
                response = requests.get(status_url, headers=headers, timeout=POLL_READ_TIMEOUT)
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
                consecutive_failures += 1
                print(
                    f"[VideoAPI] status poll attempt {consecutive_failures}/"
                    f"{POLL_MAX_CONSECUTIVE_FAILURES} failed "
                    f"({type(exc).__name__}); worker may be busy, retrying in "
                    f"{POLL_FAILURE_BACKOFF_SECONDS}s"
                )
                if consecutive_failures >= POLL_MAX_CONSECUTIVE_FAILURES:
                    print(
                        f"[VideoAPI] status endpoint unreachable for "
                        f"{consecutive_failures} consecutive attempts; giving up on task "
                        f"{task_id}"
                    )
                    return False
                time.sleep(POLL_FAILURE_BACKOFF_SECONDS)
                continue

            # A transient gateway error should not end the whole run; retry.
            if response.status_code in _RETRYABLE_POST_STATUSES:
                consecutive_failures += 1
                print(
                    f"[VideoAPI] status poll returned {response.status_code} "
                    f"({consecutive_failures}/{POLL_MAX_CONSECUTIVE_FAILURES}); "
                    f"retrying in {POST_RETRY_BACKOFF_SECONDS}s"
                )
                if consecutive_failures >= POLL_MAX_CONSECUTIVE_FAILURES:
                    print(f"[VideoAPI] too many retryable errors; giving up on task {task_id}")
                    return False
                time.sleep(POST_RETRY_BACKOFF_SECONDS)
                continue

            # A 404 here means the server no longer knows this task. MoneyPrinterTurbo
            # keeps task state in memory, so a container restart wipes in-flight jobs.
            # That is an infrastructure event, not a generation failure, and it must be
            # reported distinctly: retrying cannot recover a task that no longer exists,
            # but the operator needs to know to look at the container, not the prompt.
            if response.status_code == 404:
                print(
                    f"[VideoAPI] task {task_id} returned 404; the server has no record of "
                    f"it. This usually means the video API container restarted and lost "
                    f"in-memory task state. The job cannot be resumed; the container "
                    f"health needs checking before the next run."
                )
                return False

            response.raise_for_status()
            consecutive_failures = 0
            result = response.json()

            data = result.get('data') or {}
            # A terminal failure state must not be mistaken for "still working".
            # MoneyPrinterTurbo reports state numerically: -1 = failed, 1 = complete,
            # 4 = processing. Older deployments used string states, so handle both.
            raw_state = data.get('status')
            if raw_state in (None, ''):
                raw_state = data.get('state')
            state = str(raw_state if raw_state is not None else '').lower()

            failed_states = {'failed', 'error', 'cancelled', 'canceled', '-1', '-2'}
            complete_states = {'complete', 'completed', 'success', 'done', '1'}

            if state in failed_states:
                detail = data.get('error') or data.get('message') or ''
                print(
                    f"Task {task_id} entered terminal state '{state}'"
                    + (f": {detail}" if detail else ".")
                )
                return False

            if state in complete_states and data.get('progress') != 100:
                print(f"Task {task_id} reported state '{state}' without progress=100; accepting completion.")
                return True

            if data.get('progress') == 100:
                print("Task completed successfully.")
                return True
            elif 'progress' in data:
                print(f"Task progress: {data['progress']}%")
                time.sleep(10)  # Sleep for 10 seconds before polling again
            else:
                print("Task progress information is missing.")
                return False
    except requests.exceptions.HTTPError as err:
        print(f"HTTP error occurred: {err} - Status code: {response.status_code}")
        return False
    except requests.exceptions.RequestException as err:
        print(f"[VideoAPI] status poll transport error: {type(err).__name__}: {err}")
        return False
    except Exception as e:
        print(f"An error occurred: {e}")
        return False


def sanitize_filename(filename):
    """Sanitizes a string to be safe for use as a filename."""
    # Remove double quotes and other special characters except for alphanumeric, underscores, hyphens, and periods
    sanitized = re.sub(r'[^\w\-.]', '_', filename)
    # Convert any non-ASCII characters (e.g., Chinese) to their closest ASCII equivalent
    sanitized = unidecode.unidecode(sanitized)
    # Replace spaces with underscores after converting non-ASCII characters
    sanitized = sanitized.replace(" ", "_")
    return sanitized

def download_video(video_url, video_subject, save_path="downloaded_videos"):
    """
    Downloads a video from a given URL, using the video subject as the filename, and saves it to a specified path.

    Args:
    video_url (str): URL of the video to download.
    video_subject (str): Subject of the video to use as the filename.
    save_path (str): Local directory path where the video will be saved.

    Returns:
    str: Path to the downloaded video file.
    """
    if not os.path.exists(save_path):
        os.makedirs(save_path)  # Create the directory if it does not exist

    # Sanitize the video_subject to create a safe filename
    safe_filename = sanitize_filename(video_subject) + ".mp4"
    local_filename = os.path.join(save_path, safe_filename)

    try:
        # The video API now requires X-API-Key on task file downloads (401 without it).
        api_key = os.getenv('API_KEY', '')
        headers = {'X-API-Key': api_key} if api_key else {}
        with requests.get(video_url, stream=True, headers=headers) as r:
            r.raise_for_status()  # Check that the request was successful
            with open(local_filename, 'wb') as f:
                for chunk in r.iter_content(chunk_size=8192):  # Download the file in chunks
                    f.write(chunk)
        return local_filename
    except requests.exceptions.HTTPError as err:
        print(f"HTTP error occurred: {err} - Status code: {r.status_code}")
        return None
    except Exception as e:
        print(f"An error occurred: {e}")
        return None