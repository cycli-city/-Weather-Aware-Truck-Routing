import clsx from "clsx";
import { Check, MapPin } from "lucide-react";
import { useId, useState, type KeyboardEvent } from "react";

import { usePlaceSearch } from "../../api/queries";
import type { Place } from "../../api/types";
import { Spinner } from "../../components/Spinner";
import { useDebouncedValue } from "../../lib/hooks";
import styles from "./LocationField.module.css";
import type { LocationValue } from "./tripForm";

interface LocationFieldProps {
  label: string;
  value: LocationValue | null;
  onChange: (value: LocationValue | null) => void;
  placeholder?: string;
  error?: string | undefined;
}

/**
 * Place search following the WAI-ARIA 1.2 combobox pattern: the input keeps
 * focus while arrow keys move a virtual cursor through the suggestions.
 */
export function LocationField({ label, value, onChange, placeholder, error }: LocationFieldProps) {
  const id = useId();
  const listId = `${id}-listbox`;
  const [text, setText] = useState(value?.label ?? "");
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const query = useDebouncedValue(text, 250);
  const search = usePlaceSearch(open && !value ? query : "");
  const results = search.data?.results ?? [];

  // Reflect selections made elsewhere (example trips, swapping endpoints) by
  // adjusting state during render, as React recommends over a syncing effect.
  const [renderedValue, setRenderedValue] = useState(value);
  if (value !== renderedValue) {
    setRenderedValue(value);
    if (value) setText(value.label);
  }

  const choose = (place: Place) => {
    onChange({ label: place.label, lat: place.lat, lon: place.lon });
    setText(place.label);
    setOpen(false);
    setActiveIndex(-1);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActiveIndex((index) => Math.min(results.length - 1, Math.max(0, index + step)));
    } else if (event.key === "Enter" && open && results.length > 0) {
      event.preventDefault(); // choose a suggestion instead of submitting the form
      const place = results[activeIndex >= 0 ? activeIndex : 0];
      if (place) choose(place);
    } else if (event.key === "Escape") {
      setOpen(false);
      setActiveIndex(-1);
    }
  };

  const showList = open && !value && query.trim().length >= 2;
  const status = search.isError
    ? "Place search is unavailable right now."
    : search.isSuccess && results.length === 0 && !search.isFetching
      ? "No matching places. Try a city, ZIP code or “lat, lon”."
      : null;

  return (
    <div className={styles.field}>
      <label htmlFor={id} className={styles.label}>
        {label}
      </label>
      <div className={clsx(styles.control, error && styles.invalid)}>
        <MapPin size={16} className={styles.icon} aria-hidden="true" />
        <input
          id={id}
          className={styles.input}
          type="text"
          role="combobox"
          autoComplete="off"
          spellCheck={false}
          placeholder={placeholder}
          value={text}
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={showList && activeIndex >= 0 ? `${id}-${activeIndex}` : undefined}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${id}-error` : undefined}
          onChange={(event) => {
            setText(event.target.value);
            setOpen(true);
            setActiveIndex(-1);
            if (value) onChange(null);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setOpen(false)}
          onKeyDown={onKeyDown}
        />
        {search.isFetching ? <Spinner size={14} /> : null}
        {value ? (
          <Check size={16} className={styles.selected} aria-label="Location selected" />
        ) : null}
      </div>

      <ul
        id={listId}
        role="listbox"
        aria-label={`${label} suggestions`}
        className={styles.listbox}
        hidden={!showList}
      >
        {results.map((place, index) => (
          <li
            key={`${place.lat},${place.lon}`}
            id={`${id}-${index}`}
            role="option"
            aria-selected={index === activeIndex}
            className={styles.option}
            // Choosing on mousedown (and preventing the default focus change)
            // keeps focus in the input; keyboard selection is handled there.
            onMouseDown={(event) => {
              event.preventDefault();
              choose(place);
            }}
            onMouseEnter={() => setActiveIndex(index)}
          >
            <span className={styles.optionName}>{place.name}</span>
            <span className={styles.optionRegion}>
              {[place.region, place.country_code].filter(Boolean).join(", ")}
            </span>
          </li>
        ))}
        {status ? (
          <li className={styles.status} role="presentation">
            {status}
          </li>
        ) : null}
      </ul>

      {error ? (
        <p id={`${id}-error`} className={styles.error}>
          {error}
        </p>
      ) : null}
    </div>
  );
}
