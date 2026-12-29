# fish completion for jcal

function __jcal_words
    # What was typed so far, without options and their values
    set -l skip 0
    for word in (commandline -opc)[2..]
        if test $skip = 1
            set skip 0
        else if contains -- $word -n --days -c --calendar -i --ignore -s --search -u --url --view
            set skip 1
        else if not string match -q -- '-*' $word
            echo $word
        end
    end
end

function __jcal_no_word
    test (count (__jcal_words)) = 0
end

function __jcal_reload
    set -l words (__jcal_words)
    test (count $words) = 1; and contains -- $words[1] reload fetch
end

function __jcal_calendars
    set -l url
    set -l words (commandline -opc)
    for i in (seq (count $words))
        switch $words[$i]
            case -u --url
                set url --url=$words[(math $i + 1)]
            case '--url=*'
                set url $words[$i]
        end
    end
    # backend, tab, name: fish wants the name first
    jcal calendars $url 2>/dev/null | string replace -r '^([^\t]*)\t(.*)$' '$2\t$1'
end

complete -c jcal -f

complete -c jcal -n __jcal_no_word -a now -d 'What is happening right now'
complete -c jcal -n __jcal_no_word -a next -d 'The next event'
complete -c jcal -n __jcal_no_word -a join -d 'Open the current meeting'
complete -c jcal -n __jcal_no_word -a tui -d 'Browse the calendar'
complete -c jcal -n __jcal_no_word -a calendars -d 'The calendars that have events'
complete -c jcal -n __jcal_no_word -a meta -d 'Last update and number of events'
complete -c jcal -n __jcal_no_word -a reload -d 'Fetch the calendars again'
complete -c jcal -n __jcal_no_word -a 'today tomorrow yesterday' -d Day
complete -c jcal -n __jcal_no_word -a 'monday tuesday wednesday thursday friday saturday sunday' -d 'The next one'
complete -c jcal -n __jcal_no_word -a week -d 'Monday to Sunday'
complete -c jcal -n __jcal_no_word -a next-week -d 'The week after'
complete -c jcal -n __jcal_reload -a 'google exchange confluence' -d Backend

complete -c jcal -s h -l help -d 'Show the help'
complete -c jcal -s V -l version -d 'Show the version'
complete -c jcal -s j -l json -d 'Print short JSON'
complete -c jcal -s r -l raw -d 'Print the JSON of the API'
complete -c jcal -s W -l wide -d 'Also show calendar, organizer and description'
complete -c jcal -s a -l all -d 'Include events that have ended'
complete -c jcal -s n -l days -x -a '2 3 5 7 14 30' -d 'Show several days'
complete -c jcal -s c -l calendar -x -a '(__jcal_calendars)' -d 'Only this calendar'
complete -c jcal -s i -l ignore -x -a '(__jcal_calendars)' -d 'Leave this calendar out'
complete -c jcal -s s -l search -x -d 'Only matching events'
complete -c jcal -s p -l print -d 'join: print the link'
complete -c jcal -l view -x -a 'agenda day week month' -d 'tui: the view to start with'
complete -c jcal -s u -l url -x -d 'Address of jcalapi'
complete -c jcal -l completions -x -a 'bash fish zsh' -d 'Print the completions for a shell'
