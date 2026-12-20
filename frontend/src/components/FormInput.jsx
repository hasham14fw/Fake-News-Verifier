"use client";

export default function FormInput({
  label,
  name,
  type = "text",
  value,
  onChange,
  placeholder = "",
  error = "",
  required = false,
  multiline = false,
  rows = 5,
}) {
  const inputId = `field-${name}`;

  return (
    <div className="form-group">
      {label && (
        <label htmlFor={inputId} className="form-label">
          {label} {required && <span style={{ color: "#fca5a5" }}>*</span>}
        </label>
      )}
      {multiline ? (
        <textarea
          id={inputId}
          name={name}
          value={value}
          onChange={onChange}
          placeholder={placeholder}
          rows={rows}
          className="form-textarea"
          aria-invalid={Boolean(error)}
        />
      ) : (
        <input
          id={inputId}
          name={name}
          type={type}
          value={value}
          onChange={onChange}
          placeholder={placeholder}
          className="form-input"
          aria-invalid={Boolean(error)}
        />
      )}
      {error && <span className="form-error">{error}</span>}
    </div>
  );
}
