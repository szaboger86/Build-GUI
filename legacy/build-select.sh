#!/bin/bash
# ============================================================
# Build és Backup Varázsló
#
# Főmenü:
#   1) Biztonsági mentés készítése
#   2) Build készítése
#   3) Kilépés
#
# Nyilakkal (fel/le) navigálható menük, Enterrel választva.
# ============================================================

set -uo pipefail

PROJECTS_ROOT="$HOME/Projects-helyi"
GENERIC_BUILDER="$PROJECTS_ROOT/Build-GUI/build-generic-deb.sh"   # saját packaging/ nélküli projektekhez
BACKUP_ROOT="/media/szaboger/BACKUP"
MENTESEK_ROOT="$HOME/Mentések"

# ------------------------------------------------------------
# pv (Pipe Viewer) ellenőrzése és automatikus telepítése.
# A backup tömörítésnél kell a % -os progress barhoz.
# ------------------------------------------------------------
ensure_pv_installed() {
    if command -v pv >/dev/null 2>&1; then
        return 0
    fi

    echo "A 'pv' csomag nincs telepítve, telepítés folyamatban..."
    if sudo apt-get install -y pv >/dev/null 2>&1; then
        echo "'pv' sikeresen telepítve."
        return 0
    else
        echo "A 'pv' telepítése nem sikerült, egyszerű szöveges jelzéssel folytatjuk." >&2
        return 1
    fi
}

# ------------------------------------------------------------
# Spinner - háttérben futó folyamathoz (pl. build_deb.sh).
#
# Használat:
#   some_command &
#   spinner $! "Build fut..."
# ------------------------------------------------------------
spinner() {
    local pid="$1"
    local message="$2"
    local frames='|/-\'
    local i=0

    while kill -0 "$pid" 2>/dev/null; do
        i=$(( (i + 1) % 4 ))
        printf "\r%s %s" "${frames:$i:1}" "$message"
        sleep 0.15
    done
    printf "\r%s\n" "$(printf '%*s' "$(( ${#message} + 2 ))" "")"
}

# ------------------------------------------------------------
# Általános nyilas menü függvény
#
# Használat:
#   arrow_menu "Cím" opció1 opció2 opció3 ...
#
# A kiválasztott index (0-tól) a CHOICE_INDEX globális
# változóban tér vissza. Escape vagy 'q' esetén CHOICE_INDEX=-1.
# ------------------------------------------------------------
arrow_menu() {
    local title="$1"
    shift
    local options=("$@")
    local count="${#options[@]}"
    local selected=0
    local key

    while true; do
        clear
        echo "$title"
        echo "------------------------------------------------------------"
        echo
        for i in "${!options[@]}"; do
            if [ "$i" -eq "$selected" ]; then
                echo "  > ${options[$i]}"
            else
                echo "    ${options[$i]}"
            fi
        done
        echo
        echo "(Navigálás: fel/le nyilak, kiválasztás: Enter, kilépés: q)"

        IFS= read -rsn1 key

        if [ "$key" = "" ]; then
            # Enter
            CHOICE_INDEX=$selected
            return 0
        elif [ "$key" = "q" ] || [ "$key" = "Q" ]; then
            CHOICE_INDEX=-1
            return 0
        elif [ "$key" = $'\x1b' ]; then
            # Escape szekvencia eleje - beolvassuk a következő 2 karaktert
            read -rsn2 -t 0.1 rest
            key="$key$rest"
            case "$key" in
                $'\x1b[A') # Fel nyíl
                    selected=$(( (selected - 1 + count) % count ))
                    ;;
                $'\x1b[B') # Le nyíl
                    selected=$(( (selected + 1) % count ))
                    ;;
            esac
        fi
    done
}

# ============================================================
# BUILD ÁG
# ============================================================

# Egy (projekt -> változatlista) bejegyzés hozzáfűzése.
append_variant() {
    local proj="$1" var="$2"
    if [ -z "${PROJECT_VARIANTS[$proj]+x}" ]; then
        PROJECT_VARIANTS["$proj"]="$var"
    else
        PROJECT_VARIANTS["$proj"]="${PROJECT_VARIANTS[$proj]}|$var"
    fi
}

# Stdin: a projekt gyökerének fájlnevei (soronként). Igaz (0), ha van értelmezhető
# belépési pont, vagyis az általános csomagoló (build-generic-deb.sh) építeni tud belőle.
has_generic_entry() {
    local names n py=0 other=0
    names="$(cat)"
    while IFS= read -r n; do
        case "$n" in
            main.py|app.py|__main__.py) return 0 ;;
            *.py) py=$((py + 1)) ;;
        esac
    done <<< "$names"
    [ "$py" -eq 1 ] && return 0
    # <projekt>.py (a névvel való egyezést a builder is ellenőrzi)
    [ "$py" -gt 1 ] && [ -n "${GENERIC_PROJECT:-}" ] && grep -qx "${GENERIC_PROJECT}.py" <<< "$names" && return 0
    return 1
}

do_build() {
    if [ ! -d "$PROJECTS_ROOT" ]; then
        echo "Nem található: $PROJECTS_ROOT" >&2
        read -rp "Nyomj Entert a folytatáshoz..."
        return
    fi

    # A PROJECTS_ROOT alatti projektek kétféle felépítésűek lehetnek:
    #
    #   MAPPA-MÓD:  <projekt>/<változat>/packaging/deb/build_deb.sh
    #               (a változat külön mappa: stable/, preview/, Lenovo-LOQ/ ...)
    #
    #   GIT-MÓD:    <projekt>/.git  +  main / preview / dev ágak,
    #               mindegyik ágon packaging/deb/build_deb*.sh.
    #               Itt NEM váltunk ágat: 'git archive <ág>'-gal egy
    #               ideiglenes mappába csomagoljuk a kiválasztott ágat,
    #               ott buildelünk, majd a build_deb*.sh kimeneti mappájától
    #               FÜGGETLENÜL, egy 'find'-dal megkeressük a frissen épült
    #               .deb-et bárhol az ideiglenes mappában (mert projektenként
    #               eltérhet, hova teszi: build/, dist/, packaging/deb/dist/
    #               stb.), és azt másoljuk a <projekt>/build/-be.
    #               A nyitott munkamásolatot (amin épp dolgozol) nem érinti.
    #
    # A "dev" ágból/mappából egyik módban sem buildelünk (fejlesztés alatt).

    declare -A PROJECT_VARIANTS   # projekt -> "variant1|variant2|..."
    declare -A BUILD_KIND         # "projekt::variant" -> "folder" | "git"
    declare -A BUILD_REF          # folder: a build_deb.sh teljes útja
                                  # git:    "<repo_út>\t<ág>\t<script_relatív_út>"

    local project_dir project_name
    for project_dir in "$PROJECTS_ROOT"/*/; do
        project_dir="${project_dir%/}"
        project_name="$(basename "$project_dir")"

        if [ -d "$project_dir/.git" ]; then
            # --- GIT-MÓD ---
            local branch script_rel variant key
            while IFS= read -r branch; do
                case "$branch" in dev|DEV|HEAD|"") continue ;; esac
                script_rel="$(git -C "$project_dir" ls-tree -r --name-only "$branch" 2>/dev/null \
                    | grep -E '^packaging/deb/build_deb[^/]*\.sh$' | head -1)"
                variant="[${branch}]"
                if [ -z "$script_rel" ]; then
                    # nincs saját csomagolás: általános csomagoló, ha van belépési pont
                    GENERIC_PROJECT="$(printf '%s' "$project_name" | tr 'A-Z_ ' 'a-z--')"
                    git -C "$project_dir" ls-tree --name-only "$branch" 2>/dev/null | has_generic_entry || continue
                    script_rel="__generic__"
                    variant="[${branch}] (automatikus csomagolás)"
                fi
                key="${project_name}::${variant}"
                BUILD_KIND["$key"]="git"
                BUILD_REF["$key"]="${project_dir}"$'\t'"${branch}"$'\t'"${script_rel}"
                append_variant "$project_name" "$variant"
            done < <(git -C "$project_dir" for-each-ref --format='%(refname:short)' refs/heads/)
        else
            # --- MAPPA-MÓD ---
            local script rel before rest branch_name sub_variant variant key
            while IFS= read -r script; do
                [ -z "$script" ] && continue
                rel="${script#"$project_dir"/}"
                before="${rel%/packaging/deb/build_deb.sh}"   # pl. "stable/Lenovo-LOQ" | "preview" | ""
                rest="$before"
                IFS='/' read -ra parts <<< "$rest"
                branch_name="${parts[0]:-}"
                case "$branch_name" in dev|DEV) continue ;; esac
                sub_variant=""
                [ "${#parts[@]}" -ge 2 ] && sub_variant="${parts[1]}"
                if [ -z "$branch_name" ]; then
                    variant="(alap)"
                elif [ -n "$sub_variant" ]; then
                    variant="${sub_variant} [${branch_name}]"
                else
                    variant="[${branch_name}]"
                fi
                key="${project_name}::${variant}"
                BUILD_KIND["$key"]="folder"
                BUILD_REF["$key"]="$script"
                append_variant "$project_name" "$variant"
            done < <(find "$project_dir" -type f -path "*/packaging/deb/build_deb.sh" | sort)
            if [ -z "${PROJECT_VARIANTS[$project_name]+x}" ]; then
                GENERIC_PROJECT="$(printf '%s' "$project_name" | tr 'A-Z_ ' 'a-z--')"
                if ls -1 "$project_dir" 2>/dev/null | has_generic_entry; then
                    variant="(automatikus csomagolás)"
                    key="${project_name}::${variant}"
                    BUILD_KIND["$key"]="generic"
                    BUILD_REF["$key"]="$project_dir"
                    append_variant "$project_name" "$variant"
                fi
            fi
        fi
    done

    if [ "${#PROJECT_VARIANTS[@]}" -eq 0 ]; then
        echo "Nem található build-elhető projekt itt: $PROJECTS_ROOT" >&2
        read -rp "Nyomj Entert a folytatáshoz..."
        return
    fi

    mapfile -t PROJECT_NAMES < <(printf '%s\n' "${!PROJECT_VARIANTS[@]}" | sort)

    arrow_menu "Build készítése - válassz projektet:" "${PROJECT_NAMES[@]}" "Vissza a főmenübe"
    if [ "$CHOICE_INDEX" -eq -1 ] || [ "$CHOICE_INDEX" -eq "${#PROJECT_NAMES[@]}" ]; then
        return
    fi

    selected_project="${PROJECT_NAMES[$CHOICE_INDEX]}"
    IFS='|' read -ra variants <<< "${PROJECT_VARIANTS[$selected_project]}"

    local chosen_variant
    if [ "${#variants[@]}" -eq 1 ]; then
        chosen_variant="${variants[0]}"
    else
        arrow_menu "$selected_project - válassz változatot:
(git-ágaknál: a COMMITOLT állapotból épít, függetlenül attól,
melyik ág van most VSCode-ban megnyitva)" "${variants[@]}" "Vissza"
        if [ "$CHOICE_INDEX" -eq -1 ] || [ "$CHOICE_INDEX" -eq "${#variants[@]}" ]; then
            return
        fi
        chosen_variant="${variants[$CHOICE_INDEX]}"
    fi

    local key kind ref
    key="${selected_project}::${chosen_variant}"
    kind="${BUILD_KIND[$key]}"
    ref="${BUILD_REF[$key]}"

    clear
    echo "== Build indul: $selected_project ($chosen_variant) =="
    echo

    local build_log deb_out_dir
    build_log="$(mktemp)"

    if [ "$kind" = "git" ]; then
        local repo branch script_rel
        IFS=$'\t' read -r repo branch script_rel <<< "$ref"
        deb_out_dir="$repo/build"
        echo "Git-mód: 'git archive $branch' -> ideiglenes mappa -> build"
        echo "(a nyitott munkamásolatot nem érinti)"
        echo
        echo "FONTOS: ez a(z) '$branch' ág COMMITOLT állapotából épít,"
        echo "FÜGGETLENÜL attól, hogy VSCode-ban épp melyik ág van kijelölve."
        echo "(A .git mappa mindhárom ág teljes történetét tartalmazza,"
        echo "nem csak az aktívat - a 'git archive' ebből dolgozik.)"
        echo
        (
            set -e
            tmp="$(mktemp -d)"
            trap 'rm -rf "$tmp"' EXIT
            git -C "$repo" archive "$branch" | tar -x -C "$tmp"
            export BUILD_COMMIT="$(git -C "$repo" rev-parse --short "$branch" 2>/dev/null)"
            cd "$tmp"
            if [ "$script_rel" = "__generic__" ]; then
                : > "$tmp/.build-start"
                BUILD_BRANCH="$branch" BUILD_PROJECT_NAME="$selected_project" "$GENERIC_BUILDER" "$tmp"
                script_rel=".build-start"
            else
                chmod +x "$tmp/$script_rel"
                BUILD_BRANCH="$branch" "./$script_rel"
            fi

            # A build_deb*.sh kimeneti mappája projektenként eltérhet
            # (build/, dist/, packaging/deb/dist/ ...), ezért NEM fix
            # útvonalról másolunk, hanem megkeressük a frissen épült
            # .deb-et bárhol a tmp mappában.
            mkdir -p "$deb_out_dir"
            found_deb="$(find "$tmp" -maxdepth 6 -name '*.deb' -newer "$tmp/$script_rel" 2>/dev/null | head -1)"
            if [ -z "$found_deb" ]; then
                # fallback: bármelyik .deb a tmp-ben, korra tekintet nélkül
                found_deb="$(find "$tmp" -maxdepth 6 -name '*.deb' 2>/dev/null | head -1)"
            fi
            if [ -z "$found_deb" ]; then
                echo "Hiba: nem található .deb fájl a build után ($tmp alatt)." >&2
                exit 1
            fi
            dest_deb="$deb_out_dir/$(basename "$found_deb")"
            cp "$found_deb" "$dest_deb"
            echo "==> Copied: $dest_deb"
        ) > "$build_log" 2>&1 &
    elif [ "$kind" = "generic" ]; then
        deb_out_dir="$ref/build"
        BUILD_PROJECT_NAME="$selected_project" "$GENERIC_BUILDER" "$ref" > "$build_log" 2>&1 &
    else
        local build_script="$ref"
        deb_out_dir="$(dirname "$(dirname "$(dirname "$build_script")")")/build"
        chmod +x "$build_script"
        "$build_script" > "$build_log" 2>&1 &
    fi
    local build_pid=$!

    spinner "$build_pid" "Build fut: $selected_project ($chosen_variant)..."
    wait "$build_pid"
    local build_status=$?

    echo
    cat "$build_log"
    local copied_line
    copied_line="$(grep -E '^==> Copied:' "$build_log" | tail -1)"

    local built_line
    built_line="$(grep -E '^==> Built:' "$build_log" | tail -1)"
    rm -f "$build_log"

    echo
    if [ "$build_status" -ne 0 ]; then
        echo "A build hibával lépett ki (kilépési kód: $build_status)." >&2
    elif [ "$kind" = "git" ]; then
        if [ -n "$copied_line" ]; then
            echo "Kész. A .deb ide került: $deb_out_dir/"
            echo "  ${copied_line#==> Copied: }"
        else
            echo "Kész. Keresd itt: $deb_out_dir/"
        fi
    elif [ -n "$built_line" ]; then
        echo "Kész. A .deb itt található: ${built_line#==> Built: }"
    else
        echo "Kész. Keresd itt: $deb_out_dir/"
    fi
    read -rp "Nyomj Entert a folytatáshoz..."
}

# ============================================================
# BACKUP ÁG
# ============================================================

check_backup_drive() {
    while [ ! -d "$BACKUP_ROOT" ]; do
        echo "Nem elérhető a backup meghajtó: $BACKUP_ROOT" >&2
        read -rp "Újrapróbálod? (i/n): " retry
        case "$retry" in
            i|I) continue ;;
            *) return 1 ;;
        esac
    done
    return 0
}

do_backup() {
    arrow_menu "Biztonsági mentés - mit mentsünk?" \
        "Egy kiválasztott projekt (az ágaival együtt)" \
        "A teljes Projects-helyi mappa" \
        "Szoftvereink mentés fájljai ($MENTESEK_ROOT)" \
        "Vissza a főmenübe"

    case "$CHOICE_INDEX" in
        -1|3)
            return
            ;;
        0)
            backup_single_project
            ;;
        1)
            backup_everything
            ;;
        2)
            backup_software_saves
            ;;
    esac
}

backup_software_saves() {
    if [ ! -d "$MENTESEK_ROOT" ]; then
        echo "Nem található: $MENTESEK_ROOT" >&2
        read -rp "Nyomj Entert a folytatáshoz..."
        return
    fi

    run_backup "$MENTESEK_ROOT" "Szoftver_Mentesek"
}

backup_single_project() {
    if [ ! -d "$PROJECTS_ROOT" ]; then
        echo "Nem található: $PROJECTS_ROOT" >&2
        read -rp "Nyomj Entert a folytatáshoz..."
        return
    fi

    mapfile -t PROJECTS < <(find "$PROJECTS_ROOT" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort)

    if [ "${#PROJECTS[@]}" -eq 0 ]; then
        echo "Nincs egyetlen projekt sem itt: $PROJECTS_ROOT" >&2
        read -rp "Nyomj Entert a folytatáshoz..."
        return
    fi

    arrow_menu "Melyik projektet mentsem?" "${PROJECTS[@]}" "Vissza"
    if [ "$CHOICE_INDEX" -eq -1 ] || [ "$CHOICE_INDEX" -eq "${#PROJECTS[@]}" ]; then
        return
    fi

    selected="${PROJECTS[$CHOICE_INDEX]}"
    source_dir="$PROJECTS_ROOT/$selected"

    run_backup "$source_dir" "$selected"
}

backup_everything() {
    run_backup "$PROJECTS_ROOT" "Projects-helyi_teljes"
}

# run_backup <forrás_mappa> <archívum_alapnév>
run_backup() {
    local source_dir="$1"
    local archive_basename="$2"

    if ! check_backup_drive; then
        echo "Mentés megszakítva - nincs elérhető backup meghajtó."
        read -rp "Nyomj Entert a folytatáshoz..."
        return
    fi

    local date_str
    date_str="$(date +%Y-%m-%d)"
    local archive_name="${archive_basename}_${date_str}.tar.gz"
    local archive_path="$BACKUP_ROOT/$archive_name"

    clear
    echo "== Biztonsági mentés készül =="
    echo "Forrás: $source_dir"
    echo "Cél:    $archive_path"
    echo
    echo "(venv / .venv mappák kizárva, bármilyen mélységben)"
    echo

    # A forrás szülőmappájából indulva tömörítünk, hogy az archívumban
    # a projekt neve legyen a legfelső mappa, ne a teljes elérési út.
    local parent_dir
    parent_dir="$(dirname "$source_dir")"
    local base_name
    base_name="$(basename "$source_dir")"

    local have_pv=0
    if ensure_pv_installed; then
        have_pv=1
    fi

    local tar_status
    if [ "$have_pv" -eq 1 ]; then
        # Méret becslése a %-os progress barhoz (a kizárt venv nélkül).
        echo "Méret becslése..."
        local total_size
        total_size="$(du -sb --exclude="venv" --exclude=".venv" "$source_dir" 2>/dev/null | cut -f1)"
        total_size="${total_size:-0}"

        tar --exclude="venv" \
            --exclude=".venv" \
            -cf - \
            -C "$parent_dir" \
            "$base_name" \
            | pv -s "$total_size" \
            | gzip > "$archive_path"
        tar_status=$?
    else
        echo "Tömörítés folyamatban (nincs pv, egyszerű jelzéssel)..."
        (
            tar --exclude="venv" \
                --exclude=".venv" \
                -czf "$archive_path" \
                -C "$parent_dir" \
                "$base_name"
        ) &
        local tar_pid=$!
        spinner "$tar_pid" "Tömörítés: $base_name..."
        wait "$tar_pid"
        tar_status=$?
    fi

    if [ "$tar_status" -eq 0 ]; then
        echo
        echo "Kész: $archive_path"
    else
        echo
        echo "Hiba történt a tömörítés közben." >&2
    fi

    read -rp "Nyomj Entert a folytatáshoz..."
}

# ============================================================
# FŐMENÜ
# ============================================================

while true; do
    arrow_menu "Build készítés és Backup Varázsló" \
        "Biztonsági mentés készítése" \
        "Build készítése" \
        "Kilépés"

    case "$CHOICE_INDEX" in
        -1|2)
            clear
            exit 0
            ;;
        0)
            do_backup
            ;;
        1)
            do_build
            ;;
    esac
done
