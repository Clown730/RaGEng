/**
 * Auto-wrap LaTeX-like expressions that the LLM emits without dollar-sign delimiters.
 *
 * ACI 318M-25 responses from the LLM are inconsistent: sometimes it wraps math in $...$,
 * sometimes it writes bare expressions like A_{s,min} or φS_n ≥ U.
 *
 * This module catches the common patterns and wraps them so KaTeX can render them.
 * Skips content already inside $/$$ delimiters or code fences.
 */

// Pattern 1: ( ... ) where interior has a LaTeX indicator (backslash command or _{} or ^{})
const PAREN_LATEX_RE =
  /\(\s*([^()]*(?:\\[A-Za-z]+(?:\{[^}]*\})?|\b\w+_\{[^}]*\}|\b\w+\^\{[^}]*\}|\b\w+_[A-Za-z0-9])[^()]*)\s*\)/g

// Pattern 2: bare subscript/superscript tokens NOT inside parens and not already in $
//   matches:  word_{...}  or  word^{...}  or  word_{...}^{...}
//   e.g.:  A_{s,min}  F_{ns}  \ell_d  S_n
const BARE_SUBSCRIPT_RE =
  /(?<!\$)(?<!\w)([A-Za-z\\][A-Za-z0-9\\]*(?:_\{[^}$\n]*\}|\^\{[^}$\n]*\})+)(?!\$)/g

// Pattern 3: inequality / equation lines that mix Greek text chars + subscript math
//   e.g.:  φS_n ≥ U   φF_{ns} ≥ F_{us}
//   We detect lines that start with a Greek/phi letter followed by math-like tokens
const GREEK_EQUATION_RE =
  /(?<![`$])([φλμγδεζηθικΛΜΓΔΩαβ]\s*[A-Za-z_{}\d\\≥≤=+\-*/^.,()\s]+(?:[≥≤=][A-Za-z_{}\d\\φ\s]+))(?![`$])/g

function processSegment(text: string): string {
  // Apply patterns in order; each successive application works on the result
  let out = text

  // 1. Paren-wrapped LaTeX
  out = out.replace(PAREN_LATEX_RE, (_, inner) => `$${inner.trim()}$`)

  // 2. Bare subscript/superscript tokens (word_{sub} style)
  out = out.replace(BARE_SUBSCRIPT_RE, (match) => {
    // Avoid wrapping if it's already adjacent to a $
    return `$${match}$`
  })

  // 3. Greek-letter-prefixed equation fragments
  out = out.replace(GREEK_EQUATION_RE, (match) => `$${match.trim()}$`)

  return out
}

const GREEK_MAP: Record<string, string> = {
  '\\alpha': 'α', '\\beta': 'β', '\\gamma': 'γ', '\\delta': 'δ',
  '\\epsilon': 'ε', '\\zeta': 'ζ', '\\eta': 'η', '\\theta': 'θ',
  '\\iota': 'ι', '\\kappa': 'κ', '\\lambda': 'λ', '\\mu': 'μ',
  '\\nu': 'ν', '\\xi': 'ξ', '\\pi': 'π', '\\rho': 'ρ',
  '\\sigma': 'σ', '\\tau': 'τ', '\\upsilon': 'υ', '\\phi': 'φ',
  '\\varphi': 'φ', '\\chi': 'χ', '\\psi': 'ψ', '\\omega': 'ω',
  '\\Gamma': 'Γ', '\\Delta': 'Δ', '\\Theta': 'Θ', '\\Lambda': 'Λ',
  '\\Xi': 'Ξ', '\\Pi': 'Π', '\\Sigma': 'Σ', '\\Phi': 'Φ',
  '\\Psi': 'Ψ', '\\Omega': 'Ω',
  '\\geq': '≥', '\\leq': '≤', '\\neq': '≠', '\\approx': '≈',
  '\\times': '×', '\\cdot': '·', '\\sqrt': '√', '\\infty': '∞',
  '\\pm': '±', '\\frac': '/', '\\sum': 'Σ', '\\int': '∫',
}

function flattenLatex(s: string): string {
  let out = s
  // Replace known commands first
  for (const [cmd, sym] of Object.entries(GREEK_MAP)) {
    out = out.replaceAll(cmd, sym)
  }
  // subscript: _{content} → _content (remove braces)
  out = out.replace(/_\{([^}]+)\}/g, '_$1')
  // superscript: ^{content} → ^content
  out = out.replace(/\^\{([^}]+)\}/g, '^$1')
  // remaining backslash commands → drop
  out = out.replace(/\\[A-Za-z]+/g, '')
  // leftover braces
  out = out.replace(/[{}]/g, '')
  return out.trim()
}

/** Strip LaTeX delimiters and notation → plain readable text */
export function stripLatex(text: string): string {
  return text
    // display math $$...$$
    .replace(/\$\$([\s\S]*?)\$\$/g, (_, inner) => flattenLatex(inner))
    // inline math $...$
    .replace(/\$([^$\n]+)\$/g, (_, inner) => flattenLatex(inner))
    // bare subscript/superscript tokens not already handled
    .replace(/([A-Za-z][A-Za-z0-9\\]*(?:_\{[^}$\n]*\}|\^\{[^}$\n]*\})+)/g, (m) => flattenLatex(m))
    // any remaining bare \commands
    .replace(/\\([A-Za-z]+)/g, (_, name) => GREEK_MAP[`\\${name}`] ?? name)
}

export function preprocessMath(text: string): string {
  // Split on protected regions (existing $math$, $$math$$, and code fences) and
  // only process the plain-text segments (even indices).
  const parts = text.split(/(```[\s\S]*?```|`[^`]+`|\$\$[\s\S]*?\$\$|\$[^$\n]+\$)/)
  return parts
    .map((part, i) => (i % 2 === 1 ? part : processSegment(part)))
    .join('')
}
