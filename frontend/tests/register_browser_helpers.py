"""Use the actual keypad for managed mobile fields; native inputs stay native."""
def fill_register(locator, value):
    if locator.get_attribute("data-v518-ime") != "1":
        locator.fill(value)
        return
    locator.focus()
    keys = locator.page.locator(".v513-entry-keypad:not([hidden])")
    assert keys.count() == 1
    keys.locator('[data-v513-key="clear"]').click()
    for key in str(value):
        keys.locator(f'[data-v513-key="{key}"]').click()
