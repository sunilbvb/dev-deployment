#!/usr/bin/env bash
# ===========================================================================
# Android Upload Automation
# This file contains Android deployment upload functions (runWithAndroidEnv,
# uploadAndroid, uploadAAB).
# ===========================================================================

#------------------------------------------------------------------------------
# runWithAndroidEnv - Execute commands with Android environment variables
#------------------------------------------------------------------------------
# USAGE: runWithAndroidEnv <command>
#
# EXAMPLES:
#   runWithAndroidEnv "cd '<deployment fastlane dir>' && bundle exec fastlane android upload_android track:internal"
#   runWithAndroidEnv "./gradlew assembleRelease"
#
# DESCRIPTION:
#   Executes a command with standard Android deployment environment variables.
#   Automatically passes SERVICE_ACCOUNT_JSON, ANDROID_AAB_PATH, and ANDROID_PACKAGE_NAME
#   to ensure the command receives required values.
#
# PARAMETERS:
#   $1 - command: The command to execute with Android environment variables
#
# RETURNS:
#   0 - Success: Command executed successfully
#   1 - Error: Command failed or required variables not set
#
# ENVIRONMENT VARIABLES USED:
#   - SERVICE_ACCOUNT_JSON: Path to Google Play service account JSON
#   - ANDROID_AAB_PATH: Path to AAB file
#   - ANDROID_PACKAGE_NAME: Package name for the app
#------------------------------------------------------------------------------
runWithAndroidEnv() {
    local -a cmd=("$@")
    if [ "${#cmd[@]}" -eq 0 ]; then
        echo "Error: Command must be provided"
        echo "Usage: runWithAndroidEnv <command>"
        return 1
    fi
    if [ "${#cmd[@]}" -eq 1 ] && [[ "${cmd[0]}" == *" "* ]]; then
        read -r -a cmd <<< "${cmd[0]}"
    fi

    local bundle_gemfile="${BUNDLE_GEMFILE:-}"
    if [ -z "$bundle_gemfile" ]; then
        local deployment_fastlane_dir_for_gemfile
        deployment_fastlane_dir_for_gemfile="$(resolveDeploymentFastlaneDir 2>/dev/null)" || true
        if [ -n "$deployment_fastlane_dir_for_gemfile" ] && [ -f "$deployment_fastlane_dir_for_gemfile/Gemfile" ]; then
            bundle_gemfile="$deployment_fastlane_dir_for_gemfile/Gemfile"
        elif [ -n "${MELOS_ROOT_PATH:-}" ] && [ -f "$MELOS_ROOT_PATH/Gemfile" ]; then
            bundle_gemfile="$MELOS_ROOT_PATH/Gemfile"
        fi
    fi
    
    local cmd_str="${cmd[*]}"
    if [[ "$cmd_str" == *"bundle exec"* ]]; then
        if ! BUNDLE_GEMFILE="$bundle_gemfile" bundle check >/dev/null 2>&1; then
            echo "Installing missing ruby gems (bundle install)..."
            BUNDLE_GEMFILE="$bundle_gemfile" bundle install || true
        fi
    fi

    # Check for required environment variables
    if [ -z "${SERVICE_ACCOUNT_JSON:-}" ]; then
        echo "Error: SERVICE_ACCOUNT_JSON not set"
        return 1
    fi
    
    # Execute command with environment variables
    FASTLANE_SKIP_UPDATE_CHECK=1 \
    FASTLANE_HIDE_CHANGELOG=1 \
    BUNDLE_GEMFILE="$bundle_gemfile" \
    SERVICE_ACCOUNT_JSON="$SERVICE_ACCOUNT_JSON" \
    ANDROID_AAB_PATH="${ANDROID_AAB_PATH:-}" \
    ANDROID_PACKAGE_NAME="${ANDROID_PACKAGE_NAME:-}" \
    RELEASE_NOTES_JSON="${RELEASE_NOTES_JSON:-}" \
    "${cmd[@]}"
}

#------------------------------------------------------------------------------
# explainPlayVersionCodeConflict - Detail for "does not allow any existing users
# to upgrade": compares the AAB's versionCode with the highest one on each Play
# track and prints exact Why/Fix lines. Read-only. Returns 1 (caller falls back
# to the generic hint) when either number cannot be found.
# USAGE: explainPlayVersionCodeConflict [log_file]
#------------------------------------------------------------------------------
explainPlayVersionCodeConflict() {
    local aab="${ANDROID_AAB_PATH:-}" pkg="${ANDROID_PACKAGE_NAME:-}"
    [ -n "$aab" ] && [ -n "$pkg" ] && [ -n "${SERVICE_ACCOUNT_JSON:-}" ] || return 1

    # Our build: real versionCode from the AAB (bundletool), else pubspec "+N".
    local app_dir="${aab%%/build/*}" pubspec_version="" ours="" ours_source=""
    [ -f "$app_dir/pubspec.yaml" ] && \
        pubspec_version="$(sed -nE 's/^version:[[:space:]]*([^[:space:]#]+).*/\1/p' "$app_dir/pubspec.yaml" | head -1)"
    if command -v bundletool >/dev/null 2>&1; then
        ours="$(bundletool dump manifest --bundle="$aab" --xpath=/manifest/@android:versionCode 2>/dev/null | tr -dc '0-9')"
        ours_source="the AAB"
    fi
    if [ -z "$ours" ] && [[ "$pubspec_version" == *+* ]]; then
        ours="$(printf '%s' "${pubspec_version##*+}" | tr -dc '0-9')"
        ours_source="pubspec.yaml"
    fi
    [ -n "$ours" ] || return 1

    # Google Play: highest versionCode per track (same key as the upload).
    echo "   Checking version codes on Google Play..."
    local track out codes max=0 max_track=""
    for track in internal alpha beta production; do
        out="$(FASTLANE_DISABLE_COLORS=1 runWithAndroidEnv bundle exec fastlane run google_play_track_version_codes \
            package_name:"$pkg" track:"$track" json_key:"$SERVICE_ACCOUNT_JSON" 2>/dev/null)" || continue
        codes="$(printf '%s\n' "$out" | grep -oE 'Result: \[[0-9, ]*\]' | tail -1 | tr -c '0-9\n' ' ')"
        for code in $codes; do
            if [ "$code" -gt "$max" ]; then max="$code"; max_track="$track"; fi
        done
    done
    [ "$max" -gt 0 ] || return 1

    local needed=$((max + 1))
    local suggestion="+$needed"
    [[ "$pubspec_version" == *+* ]] && suggestion="${pubspec_version%+*}+$needed"
    echo "   Why: this build has version code $ours (from $ours_source), but Google Play already has $max (track: $max_track)."
    echo "        Play needs a version code of $needed or higher."
    if [ "$ours" -gt "$max" ]; then
        echo "        (The AAB is higher than every track - another release in progress may be blocking it; check Play Console > Release overview.)"
    fi
    echo "   Fix: set 'version: $suggestion' in $app_dir/pubspec.yaml, rebuild, and upload again."
    return 0
}

#------------------------------------------------------------------------------
# verifyAabPackage - Pre-flight: the AAB's real package must equal the package we
# are about to upload to. Catches wrong flavor/package mix-ups locally, before
# a slow upload that Play would reject ("APK has the wrong package name").
# USAGE: verifyAabPackage <aab_path> <expected_package>
#------------------------------------------------------------------------------
verifyAabPackage() {
    local aab="$1" expected="$2" actual=""
    if command -v bundletool >/dev/null 2>&1; then
        actual="$(bundletool dump manifest --bundle="$aab" --xpath=/manifest/@package 2>/dev/null | tr -d '[:space:]')" || actual=""
    fi
    if [ -z "$actual" ]; then
        echo "⚠️  Could not read the package name from $aab (install bundletool to enable this check); skipping."
        return 0
    fi
    if [ "$actual" != "$expected" ]; then
        echo "❌ Package mismatch - refusing to upload."
        echo "   AAB:      $aab"
        echo "   AAB package:      $actual"
        echo "   Upload package:   $expected"
        echo "   Fix: the AAB was built for a different flavor than the one being uploaded."
        echo "        Rebuild the right flavor, or pass the matching flavor/package explicitly."
        return 1
    fi
    echo "✅ AAB package matches upload target ($actual)"
}

#------------------------------------------------------------------------------
# preflightAabForegroundService - Warn (never fails) when the AAB declares
# foreground-service permissions: Play then requires a Console declaration and
# rejects the upload without it. Checked before the upload to save a failed run.
#------------------------------------------------------------------------------
preflightAabForegroundService() {
    local aab="$1" found=""
    command -v bundletool >/dev/null 2>&1 || return 0
    found="$(bundletool dump manifest --bundle="$aab" 2>/dev/null | grep -oE 'android\.permission\.FOREGROUND_SERVICE[A-Z_]*' | sort -u | tr '\n' ' ')" || true
    [ -z "$found" ] && return 0
    echo "⚠️  Preflight: this AAB declares foreground-service permissions: $found"
    echo "   Play requires the 'Foreground service permissions' declaration (Console > App content) or the upload is rejected."
    echo "   Not needed? Remove them with tools:node=\"remove\" in the app manifest (plugins merge them in)."
    return 0
}

#------------------------------------------------------------------------------
# uploadAndroid - Upload Android AAB to Play Store
#------------------------------------------------------------------------------
# USAGE: uploadAndroid <app_name> <package_name>
#
# EXAMPLES:
#   uploadAndroid "sample_app" "com.example.sample_app"
#
# DESCRIPTION:
#   Uploads a pre-built Android AAB to Google Play Store.
#   Automatically locates the AAB file and sets up service account credentials.
#
# PARAMETERS:
#   $1 - app_name: The app name (e.g., "my_app", "store_app")
#   $2 - package_name: The Android package name for the app
#
# RETURNS:
#   0 - Success: AAB uploaded successfully
#   1 - Error: Missing parameters, file not found, or upload failed
#
# ERROR HANDLING:
#   - Validates required parameters
#   - Checks for service account file existence
#   - Verifies AAB file exists
#   - Provides clear error messages for debugging
#------------------------------------------------------------------------------
uploadAndroid() {
    local app_name package_name flavor=""

    if [ "$#" -eq 1 ]; then
        local profile="$1"
        app_name="$(getProfileValue "$profile" "app_name")"
        package_name="$(getProfileValue "$profile" "package_name")"
        flavor="$(getProfileValue "$profile" "env_name")"
        if [ "$flavor" = "null" ]; then flavor=""; fi
        if [ -z "$app_name" ] || [ "$app_name" = "null" ]; then
            # No bundled profile: treat APP_ID_FLAVOR (e.g. GYO_BUSINESS_QA) as app + flavor.
            local lower
            lower="$(printf '%s' "$profile" | tr '[:upper:]' '[:lower:]')"
            app_name="${lower%_*}"
            flavor="${lower##*_}"
            package_name="$(resolveAndroidPackageName "$app_name" "$flavor")"
            if [ -z "$package_name" ]; then
                app_name="$lower"
                flavor="default"
                package_name="$(resolveAndroidPackageName "$app_name" "$flavor")"
            fi
        fi
    else
        app_name="${1:-}"
        package_name="${2:-}"
        [[ "$package_name" != *.* ]] && flavor="$package_name"
    fi

    local tmp_json_utils="${JSON_UTILS_PATH:-}"
    if [ -n "$app_name" ] && [[ "$package_name" != com.* ]] && [ -n "$tmp_json_utils" ] && [ -f "$tmp_json_utils" ]; then
        source "$tmp_json_utils"
        local resolved_pkg
        resolved_pkg="$(getProfileValueForApp "$app_name" "package_name" "$package_name")"
        if [ -n "$resolved_pkg" ] && [ "$resolved_pkg" != "null" ]; then
            package_name="$resolved_pkg"
        fi
    fi
    if [ -n "$app_name" ] && [[ "$package_name" != *.* ]]; then
        package_name="$(resolveAndroidPackageName "$app_name" "${flavor:-default}")"
    fi

    # Validate parameters
    if [ -z "$app_name" ] || [ -z "$package_name" ]; then
        print_upload_android_validation_error
        return 1
    fi
    
    # Source utility functions with dynamic path resolution
    if [ -n "${JSON_UTILS_PATH:-}" ] && [ -f "$JSON_UTILS_PATH" ]; then
        source "$JSON_UTILS_PATH"
    fi
    
    # Setup service account JSON - use centralized workspace private_keys
    export SERVICE_ACCOUNT_JSON="$(resolvePlayServiceAccount "$app_name")"
    
    # Change to app directory
    cd "$(resolveAppDir "$app_name")" || return 1
    
    # Check if service account file exists
    if [ ! -f "$SERVICE_ACCOUNT_JSON" ]; then
        print_service_account_missing_error "$SERVICE_ACCOUNT_JSON" "$app_name"
        return 1
    fi
    
    # Find built AAB file using dedicated function
    echo "Locating AAB file..."
    local raw_aab_path
    raw_aab_path="$(findAabFile)" || return 1
    ANDROID_AAB_PATH="$(pwd)/$raw_aab_path"
    export ANDROID_AAB_PATH
    
    verifyAabPackage "$ANDROID_AAB_PATH" "$package_name" || return 1
    preflightAabForegroundService "$ANDROID_AAB_PATH"
    exportReleaseNotes "$app_name" android

    # Set package name
    export ANDROID_PACKAGE_NAME="$package_name"
    
    echo "Uploading to Play Store..."
    echo "Package: $ANDROID_PACKAGE_NAME"
    echo "AAB: $ANDROID_AAB_PATH"
    echo "Service Account: $SERVICE_ACCOUNT_JSON"
    
    # Change back to workspace root so Fastlane runs with workspace-local Gemfile/paths.
    cd "$MELOS_ROOT_PATH"
    local deployment_fastlane_dir
    deployment_fastlane_dir="$(resolveDeploymentFastlaneDir)" || return 1
    
    # Upload using Fastlane (retries a few times - Play Store's upload API can
    # also hit transient network errors on large files, same as iOS's Transporter)
    local -a cmd=(bundle exec fastlane android upload_android track:internal release_status:completed)
    if ! ( cd "$deployment_fastlane_dir" && _retryUpload "Play Store upload (Fastlane)" runWithAndroidEnv "${cmd[@]}" ); then
        print_play_store_upload_failed_error
        return 1
    fi
    
    echo "✅ Android upload completed for $app_name ($package_name)"
}

#------------------------------------------------------------------------------
# uploadAAB - Generic AAB upload with chat notifications
#------------------------------------------------------------------------------
# USAGE: uploadAAB <app_name> <env_name> [secret_file] [package_name] [internal_test_app_id]
#
# EXAMPLES:
#   uploadAAB "sample_app" "prod"
#   uploadAAB "sample_app" "prod" "prod.json" "com.example.sample_app" "123456789"
#
# This function:
#   - Sets up the environment for AAB upload
#   - Exports chat notification variables
#   - Runs the corresponding AAB upload script with notifications
#------------------------------------------------------------------------------
uploadAAB() {
    local app_name env_name secret_file package_name internal_test_app_id
    
    if [ "$#" -eq 1 ]; then
        local profile="$1"
        app_name="$(getProfileValue "$profile" "app_name")"
        env_name="$(getProfileValue "$profile" "env_name")"
        secret_file="$(getProfileValue "$profile" "secret_file")"
        package_name="$(getProfileValue "$profile" "package_name")"
        internal_test_app_id="$(getProfileValue "$profile" "internal_test_app_id")"
    else
        app_name="${1:-}"
        env_name="${2:-}"
        secret_file="${3:-}"
        package_name="${4:-}"
        internal_test_app_id="${5:-}"
    fi

    local tmp_json_utils="${JSON_UTILS_PATH:-}"
    if [ -n "$package_name" ] && [[ "$package_name" != com.* ]] && [ -z "$internal_test_app_id" ]; then
        internal_test_app_id="$package_name"
        package_name=""
    fi
    if [ -z "$secret_file" ] && [ -n "$tmp_json_utils" ] && [ -f "$tmp_json_utils" ]; then
        source "$tmp_json_utils"
        secret_file="$(getProfileValueForApp "$app_name" "secret_file" "$env_name")"
        if [ "$secret_file" = "null" ] || [ -z "$secret_file" ]; then
            secret_file="$env_name.json"
        fi
    fi
    if [ -z "$internal_test_app_id" ] && [ -n "$tmp_json_utils" ] && [ -f "$tmp_json_utils" ]; then
        source "$tmp_json_utils"
        internal_test_app_id="$(getProfileValueForApp "$app_name" "internal_test_app_id" "$env_name")"
    fi
    if [ -z "$package_name" ] && [ -n "$tmp_json_utils" ] && [ -f "$tmp_json_utils" ]; then
        source "$tmp_json_utils"
        package_name="$(getProfileValueForApp "$app_name" "package_name" "$env_name")"
    fi
    if [ -z "$package_name" ] || [ "$package_name" = "null" ]; then
        package_name="$(resolveAndroidPackageName "$app_name" "$env_name")"
    fi

    # Parameter validation
    if [ -z "$app_name" ] || [ -z "$env_name" ] || [ -z "$secret_file" ] || [ -z "$package_name" ]; then
        print_upload_aab_validation_error
        return 1
    fi
    
    # Set strict error handling
    set -euo pipefail
    
    # Navigate to workspace root for centralized Fastlane
    cd "$MELOS_ROOT_PATH"
    
    # Setup service account JSON - use centralized workspace private_keys
    export SERVICE_ACCOUNT_JSON="$(resolvePlayServiceAccount "$app_name")"
    if [ ! -f "$SERVICE_ACCOUNT_JSON" ]; then
        print_service_account_missing_error "$SERVICE_ACCOUNT_JSON" "$app_name"
        return 1
    fi

    # Export chat notification environment variables
    exportAppContents "$app_name" "$env_name" "$secret_file" "$internal_test_app_id"
    
    # Locate AAB file (from app directory)
    cd "$(resolveAppDir "$app_name")" || return 1
    local raw_aab_path
    raw_aab_path="$(findAabFile)" || exit 2
    ANDROID_AAB_PATH="$(pwd)/$raw_aab_path"
    export ANDROID_AAB_PATH
    verifyAabPackage "$ANDROID_AAB_PATH" "$package_name" || return 1
    preflightAabForegroundService "$ANDROID_AAB_PATH"
    exportReleaseNotes "$app_name" android
    export ANDROID_PACKAGE_NAME="$package_name"
    
    # Change back to workspace root so Fastlane runs with workspace-local Gemfile/paths.
    cd "$MELOS_ROOT_PATH"
    local deployment_fastlane_dir
    deployment_fastlane_dir="$(resolveDeploymentFastlaneDir)" || return 1

    # Upload to Play Store using centralized Fastlane
    local -a cmd=(bundle exec fastlane android upload_android track:internal release_status:completed)
    if ! ( cd "$deployment_fastlane_dir" && _retryUpload "Play Store upload (Fastlane)" runWithAndroidEnv "${cmd[@]}" ); then
        print_play_store_upload_failed_error
        return 1
    fi
}
