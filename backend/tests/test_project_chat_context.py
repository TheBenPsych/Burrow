"""v0.78.4: a chat inside a project always knows the project, and next-step suggestions fit the chat."""


def test_project_with_only_a_description_reaches_the_model():
    from burrow import context
    p = {"name": "Test A", "description": "A mod that adds a new biome.", "instructions": "", "notes": [
        {"title": "Ideas.md", "content": "Tall trees.", "enabled": True},
        {"title": "Off.md", "content": "Hidden.", "enabled": False}]}
    text = context.project_text(p, "")
    assert 'project "Test A"' in text and "A mod that adds a new biome." in text
    assert "this project" in text and "Ideas.md" in text and "Tall trees." in text
    assert "Off.md" not in text and "Hidden." not in text
    assert context.project_about(None) == "" and context.project_text(None) == ""


def test_instructions_still_sent():
    from burrow import context
    text = context.project_about({"name": "W", "description": "", "instructions": "Dark fantasy.", "notes": []})
    assert "Dark fantasy." in text and "What the project is for" not in text


def test_coding_in_a_story_keeps_the_project():
    from burrow import coding
    assert "# Project: X" in coding.system_for_story("Today.", "# Project: X")


def test_copied_example_suggestions_are_dropped():
    from burrow import feel
    chat = "USER: Can you see what this project is for?\n\nASSISTANT: Tell me more."
    assert feel.fit_steps(["Make it shorter", "Add a dark mode", "It's a Minecraft mod"], chat) == ["It's a Minecraft mod"]
    assert feel.fit_steps(["Add a dark mode"], "USER: my page needs a dark mode") == ["Add a dark mode"]
