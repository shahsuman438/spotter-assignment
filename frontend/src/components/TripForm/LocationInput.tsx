import { useId, useState } from 'react'
import { useGeocode } from '../../api/trips.ts'
import type { Place } from '../../api/types.ts'
import { useDebouncedValue } from '../../hooks/useDebouncedValue.ts'

interface Props {
  label: string
  value: Place | null
  onChange: (place: Place | null) => void
  error?: string
}

/** Place search combobox (WAI-ARIA combobox pattern) backed by /api/geocode. */
export function LocationInput({ label, value, onChange, error }: Props) {
  const id = useId()
  const listId = `${id}-list`
  const [text, setText] = useState(value?.label ?? '')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const [lastValue, setLastValue] = useState(value)

  // Keep the text in sync when the parent sets the value (e.g. "use example").
  if (value !== lastValue) {
    setLastValue(value)
    if (value) setText(value.label)
  }

  const query = useDebouncedValue(text, 300)
  const searching = open && (!value || value.label !== text)
  const { data: places = [], isFetching, isError } = useGeocode(searching ? query : '')
  const showList = searching && text.trim().length >= 3

  function choose(place: Place) {
    onChange(place)
    setText(place.label)
    setOpen(false)
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (!showList || places.length === 0) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActive((i) => (i + 1) % places.length)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActive((i) => (i - 1 + places.length) % places.length)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      choose(places[Math.min(active, places.length - 1)])
    } else if (e.key === 'Escape') {
      setOpen(false)
    }
  }

  return (
    <div className="field location-input">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type="text"
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList && places[active] ? `${listId}-${active}` : undefined}
        aria-invalid={Boolean(error)}
        autoComplete="off"
        placeholder="City, address or place"
        value={text}
        onChange={(e) => {
          setText(e.target.value)
          setOpen(true)
          setActive(0)
          if (value) onChange(null)
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
      />
      {showList && (
        <ul id={listId} role="listbox" className="location-input__list">
          {places.map((p, i) => (
            <li
              key={`${p.label}-${p.lat}-${p.lon}`}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              className={i === active ? 'is-active' : undefined}
              // mousedown (not click) so it fires before the input's blur closes the list
              onMouseDown={(e) => {
                e.preventDefault()
                choose(p)
              }}
              onMouseEnter={() => setActive(i)}
            >
              {p.label}
            </li>
          ))}
          {places.length === 0 && (
            <li className="location-input__status" role="presentation">
              {isError ? 'Search failed' : isFetching || query !== text ? 'Searching…' : 'No matches'}
            </li>
          )}
        </ul>
      )}
      {error && <p className="field__error">{error}</p>}
    </div>
  )
}
