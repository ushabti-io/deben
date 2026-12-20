#!/usr/bin/env bash

model=${1}
if [[ -z $1 ]]; then
  echo "Test round and model not provided"
  echo "Options: full2-qwen4, speed5-oq4h, full2-27b, speed5-cr32b"
fi

log_file="./eval-results/${model}.log"

# this is a jq solution to extract the homelab ids from cases.json, which is more robust than the grep/sed solution above
mapfile -t homelab_ids < <(jq -r '.. | .id? // empty | capture("homelab-iac#[0-9]{1,3}@(?<h>[a-f0-9]+)").h' cases.json)
mapfile -t writ_ids < <(jq -r '.. | .id? // empty | capture("writ#[0-9]{1,3}@(?<h>[a-f0-9]+)").h' cases.json)
mapfile -t ffxiv_live_map < <(jq -r '.. | .id? // empty | capture("ffxiv-live-map#[0-9]{1,3}@(?<h>[a-f0-9]+)").h' cases.json)
mapfile -t dotfiles < <(jq -r '.. | .id? // empty | capture("dotfiles#[0-9]{1,3}@(?<h>[a-f0-9]+)").h' cases.json)
mapfile -t systemone < <(jq -r '.. | .id? // empty | capture("systemone-gateway#[0-9]{1,3}@(?<h>[a-f0-9]+)").h' cases.json)

IFS=' ' read -ra current <<<"$(tac "${log_file}" | grep -m 1 -E '#[0-9]{1,3}@[a-f0-9]{10}' | awk '{print $2" "$NF}')"

current_repo=$(echo "${current[1]}" | cut -d'#' -f1)
current_pr=$(echo "${current[1]}" | cut -d'@' -f2)

div_char="-"
str="|"
printf -v pad '%*s' $((9 + ${#current[0]})) ''
divider="${str}${pad// /$div_char}|"
printf -v table_header '|%*s%*s' 18 "Current" $((${#current[0]} - 8)) " |"

printf '%s\n%s\n%s\n' "${divider}" "${table_header}" "${divider}"
printf "| Model: %-*s |\n" "${#current[0]}" "${current[0]}"
printf "| Repo:  %-*s |\n" "${#current[0]}" "${current_repo}"
printf "| PR:    %-*s |\n" "${#current[0]}" "${current_pr}"
printf '%s\n\n' "${divider}"

echo "|-------------------------|"
echo "|         STATUS          |"
echo "|-------------------------|"
echo "| Project    | Done/Total |"
echo "|-------------------------|"

print_progress() {
  local name="$1"
  shift
  local ids=("$@")
  local total=${#ids[@]}
  local completed=0
  for id in "${ids[@]}"; do
    if grep -qF "$id" "$log_file"; then
      ((completed++))
    fi
  done
  printf "| %-10s | %4s/%s\t  |\n" "$name" "$completed" "$total"
}

print_progress homelab "${homelab_ids[@]}"
print_progress writ "${writ_ids[@]}"
print_progress ffxiv "${ffxiv_live_map[@]}"
print_progress dotfiles "${dotfiles[@]}"
print_progress systemone "${systemone[@]}"
echo "|-------------------------|"
