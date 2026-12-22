"""Universal text response cleaner for TrinityCode.

This module provides robust text cleaning and code extraction
from LLM responses, handling various edge cases and formats.
"""

import ast
import re


class ResponseCleaner:
    """Universal response cleaner for LLM outputs.

    This class handles:
    - Multiple code block formats (python, javascript, typescript, go, etc.)
    - Various fence styles (```, ~~~, etc.)
    - Mixed content (explanations + code)
    - Edge cases (malformed blocks, missing fences)
    - Formatting issues (indentation, trailing whitespace)
    """

    # Code block patterns for various languages
    CODE_BLOCK_PATTERNS = [
        # Standard markdown code blocks with language
        r"```(\w*)\n(.*?)```",
        # Code blocks without language
        r"```\n(.*?)```",
        # Tilde code blocks
        r"~~~(\w*)\n(.*?)~~~",
    ]

    # Explanation markers to skip
    EXPLANATION_MARKERS = [
        "here is",
        "here's",
        "the code",
        "generated",
        "above code",
        "following code",
        "test code",
        "example code",
        "implementation",
        "solution",
        "answer",
    ]

    # Code start patterns
    CODE_START_PATTERNS = [
        r"^import\s+",
        r"^from\s+",
        r"^def\s+",
        r"^class\s+",
        r"^function\s+",
        r"^const\s+",
        r"^let\s+",
        r"^var\s+",
        r"^interface\s+",
        r"^type\s+",
        r"^struct\s+",
        r"^package\s+",
        r"^#include\s+",
        r"^using\s+",
        r"^namespace\s+",
        r"^module\s+",
        r"^export\s+",
        r"^public\s+",
        r"^private\s+",
    ]

    def __init__(self):
        """Initialize response cleaner."""
        pass

    def clean(self, response: str, language: str = "python") -> str:
        """Clean LLM response and extract code.

        Args:
            response: Raw LLM response
            language: Expected programming language (for validation)

        Returns:
            Cleaned code
        """
        if not response:
            return ""

        # Step 1: Try to extract from code blocks
        code = self._extract_from_code_blocks(response)

        if code:
            # Step 2: Clean and format extracted code
            code = self._clean_code(code)
            code = self._format_code(code)

            # Step 3: Validate
            if self._validate_code(code, language):
                return code

        # Step 4: If no code blocks, try direct extraction
        code = self._extract_direct_code(response)

        if code:
            code = self._clean_code(code)
            code = self._format_code(code)

            if self._validate_code(code, language):
                return code

        # Step 5: Last resort - return cleaned response
        return self._clean_response(response)

    def _extract_from_code_blocks(self, response: str) -> str | None:
        """Extract code from markdown code blocks.

        Args:
            response: LLM response

        Returns:
            Extracted code or None
        """
        for pattern in self.CODE_BLOCK_PATTERNS:
            matches = re.findall(pattern, response, re.DOTALL | re.MULTILINE)
            if matches:
                # Get the longest match (most complete code)
                best_match = max(
                    matches, key=lambda x: len(x) if isinstance(x, str) else len(x[-1])
                )

                code = best_match
                if isinstance(code, tuple):
                    # Pattern with language specifier
                    code = code[-1]

                # fence 本身就是明确的代码意图——直接返回
                # （print('hi') 这类简单代码没有 import/def/braces，过 _looks_like_code 会被误丢）
                return code

        return None

    def _looks_like_code(self, text: str) -> bool:
        """Check if text looks like code.

        Args:
            text: Text to check

        Returns:
            True if text looks like code
        """
        # Check for common code patterns
        code_indicators = [
            r"^import\s+",
            r"^from\s+",
            r"^def\s+",
            r"^class\s+",
            r"^function\s+",
            r"^const\s+",
            r"^let\s+",
            r"^var\s+",
            r"^interface\s+",
            r"^type\s+",
        ]

        for pattern in code_indicators:
            if re.search(pattern, text, re.MULTILINE):
                return True

        # Check for braces (common in many languages)
        if "{" in text and "}" in text:
            return True

        return False

    def _extract_direct_code(self, response: str) -> str:
        """Extract code directly from response without code blocks.

        Args:
            response: LLM response

        Returns:
            Extracted code
        """
        lines = response.split("\n")
        code_lines = []
        in_code = False
        explanation_count = 0
        code_start_count = 0

        for line in lines:
            stripped = line.strip()

            # Check if this line starts code
            if self._is_code_start(stripped):
                in_code = True
                code_start_count += 1

            # Check if this line is an explanation
            if self._is_explanation(stripped):
                if in_code:
                    explanation_count += 1
                    # Allow a few explanation lines in code
                    if explanation_count > 3:
                        in_code = False
                continue

            # If we're in code mode, collect all lines
            # (not just lines that look like code)
            if in_code:
                code_lines.append(line)

        # If we didn't find any code starts, return the whole response
        # (it might be pure code without markers)
        if code_start_count == 0 and not code_lines:
            return response

        return "\n".join(code_lines)

    def _is_code_start(self, line: str) -> bool:
        """Check if line starts a code block.

        Args:
            line: Line to check

        Returns:
            True if line starts code
        """
        for pattern in self.CODE_START_PATTERNS:
            if re.match(pattern, line):
                return True
        return False

    def _is_explanation(self, line: str) -> bool:
        """Check if line is an explanation.

        Args:
            line: Line to check

        Returns:
            True if line is explanation
        """
        if not line.startswith("#"):
            return False

        lower = line.lower()
        for marker in self.EXPLANATION_MARKERS:
            if marker in lower:
                return True
        return False

    def _clean_code(self, code: str) -> str:
        """Clean extracted code.

        Args:
            code: Raw code

        Returns:
            Cleaned code
        """
        # Remove leading/trailing whitespace
        code = code.strip()

        # Remove common prefixes/suffixes (only if they're separate lines)
        lines = code.split("\n")
        cleaned_lines = []

        prefixes_to_remove = [
            "Here is the code:",
            "Here's the code:",
            "The code:",
            "Generated code:",
            "Test code:",
            "Example code:",
            "Solution:",
            "Answer:",
        ]

        for line in lines:
            # Skip lines that are just prefixes
            if line.strip() in prefixes_to_remove:
                continue
            cleaned_lines.append(line)

        code = "\n".join(cleaned_lines)

        # Remove markdown code fences if they remain
        code = re.sub(r"^```[\w]*\n", "", code)
        code = re.sub(r"\n```$", "", code)

        # Remove excessive blank lines
        code = re.sub(r"\n{3,}", "\n\n", code)

        return code

    def _format_code(self, code: str) -> str:
        """Format code for consistency.

        Args:
            code: Code to format

        Returns:
            Formatted code
        """
        lines = code.split("\n")
        formatted_lines = []

        # Remove common indentation issues
        for line in lines:
            # Remove trailing whitespace
            line = line.rstrip()
            formatted_lines.append(line)

        # Ensure single newline at end
        formatted = "\n".join(formatted_lines)
        if formatted and not formatted.endswith("\n"):
            formatted += "\n"

        return formatted

    def _validate_code(self, code: str, language: str) -> bool:
        """Validate code syntax.

        Args:
            code: Code to validate
            language: Programming language

        Returns:
            True if code is valid
        """
        if not code:
            return False

        try:
            if language.lower() == "python":
                ast.parse(code)
                return True
            # For other languages, basic checks
            elif language.lower() in ["javascript", "typescript", "js", "ts"]:
                # Check for basic syntax issues
                if "{" in code and "}" in code:
                    return True
            elif language.lower() in ["go", "golang"]:
                # Go basic check
                if "func " in code or "package " in code:
                    return True
            else:
                # For unknown languages, assume valid if code-like
                return len(code) > 10
        except (SyntaxError, ValueError):
            return False

    def _clean_response(self, response: str) -> str:
        """Clean response when no code extraction works.

        Args:
            response: Raw response

        Returns:
            Cleaned response
        """
        # Remove common LLM artifacts
        response = re.sub(
            r"^(Sure|Of course|Certainly|Here|I\'ll|I will)", "", response, flags=re.MULTILINE
        )

        # Remove repeated markers
        response = re.sub(r"(Here is|Here\'s|The code|Generated)\s*:\s*", "", response)

        # Clean up whitespace
        response = re.sub(r"\n{3,}", "\n\n", response)

        return response.strip()

    def extract_test_code(self, response: str) -> tuple[str, bool]:
        """Extract test code specifically.

        Args:
            response: LLM response

        Returns:
            Tuple of (extracted_code, success)
        """
        code = self.clean(response, language="python")
        success = len(code) > 0

        return code, success


# Global instance for convenience
_cleaner = ResponseCleaner()


def clean_llm_response(response: str, language: str = "python") -> str:
    """Clean LLM response and extract code.

    This is a convenience function that uses the global cleaner instance.

    Args:
        response: Raw LLM response
        language: Expected programming language

    Returns:
        Cleaned code

    Raises:
        TypeError: If response is not a string
        ValueError: If language is empty or None
    """
    if not isinstance(response, str):
        raise TypeError(f"response must be str, got {type(response).__name__}")
    if not isinstance(language, str):
        raise TypeError(f"language must be str, got {type(language).__name__}")
    if not language.strip():
        raise ValueError("language cannot be empty")
    return _cleaner.clean(response, language)


def extract_test_code(response: str) -> tuple[str, bool]:
    """Extract test code from LLM response.

    This is a convenience function that uses the global cleaner instance.

    Args:
        response: Raw LLM response

    Returns:
        Tuple of (extracted_code, success)

    Raises:
        TypeError: If response is not a string
    """
    if not isinstance(response, str):
        raise TypeError(f"response must be str, got {type(response).__name__}")
    return _cleaner.extract_test_code(response)
