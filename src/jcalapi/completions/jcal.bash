# bash completion for jcal

_jcal() {
  local cur="${COMP_WORDS[COMP_CWORD]}"
  local prev="${COMP_WORDS[COMP_CWORD-1]}"
  local options="-h --help -V --version -j --json -r --raw -W --wide -a --all
    -n --days -c --calendar -i --ignore -s --search -p --print -u --url
    --view --completions"
  local days="today tomorrow yesterday monday tuesday wednesday thursday
    friday saturday sunday week next-week"
  local commands="now next join tui calendars meta reload"
  local word command="" url="" skip="" name i
  COMPREPLY=()

  # Bash splits --calendar=Work in three
  if [[ "$cur" == "=" ]]
  then
    cur=""
  elif [[ "$prev" == "=" ]]
  then
    prev="${COMP_WORDS[COMP_CWORD-2]}"
  fi

  case "$prev" in
    -c|--calendar|-i|--ignore)
      # It splits the address at its colons too
      if [[ "$COMP_LINE" =~ (-u|--url)[\ =]+([^\ ]+) ]]
      then
        url="${BASH_REMATCH[2]}"
      fi
      # Names can have spaces, and quotes that were typed already
      cur="${cur#[\"\']}"
      cur="${cur//\\/}"
      while IFS=$'\t' read -r _ name
      do
        if [[ "$name" == "$cur"* ]]
        then
          printf -v name '%q' "$name"
          COMPREPLY+=("$name")
        fi
      done < <(jcal calendars ${url:+"--url=$url"} 2>/dev/null)
      return
      ;;
    -n|--days)
      COMPREPLY=($(compgen -W "2 3 5 7 14 30" -- "$cur"))
      return
      ;;
    --view)
      COMPREPLY=($(compgen -W "agenda day week month" -- "$cur"))
      return
      ;;
    --completions)
      COMPREPLY=($(compgen -W "bash fish zsh" -- "$cur"))
      return
      ;;
    -s|--search|-u|--url)
      return
      ;;
  esac

  if [[ "$cur" == -* ]]
  then
    COMPREPLY=($(compgen -W "$options" -- "$cur"))
    return
  fi

  # The first word that is neither an option nor the value of one
  for ((i = 1; i < COMP_CWORD; i++))
  do
    word="${COMP_WORDS[i]}"
    if [[ -n "$skip" ]]
    then
      # An = or : belongs to the value, and so does what follows
      [[ "$word" == [=:] || "${COMP_WORDS[i+1]}" == ":" ]] || skip=""
      continue
    fi
    case "$word" in
      -n|--days|-c|--calendar|-i|--ignore|-s|--search|-u|--url|--view)
        skip=1
        ;;
      -*)
        ;;
      *)
        command="$word"
        break
        ;;
    esac
  done

  case "$command" in
    "")
      COMPREPLY=($(compgen -W "$commands $days" -- "$cur"))
      ;;
    reload|fetch)
      COMPREPLY=($(compgen -W "google exchange confluence" -- "$cur"))
      ;;
  esac
}

complete -F _jcal jcal
