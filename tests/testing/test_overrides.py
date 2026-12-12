# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import unittest

from aether import Injectable, Module, Provider
from aether_testing import TestApplication


@Injectable()
class GreetingService:
    def greet(self) -> str:
        return "real"


class FakeGreetingService:
    def greet(self) -> str:
        return "fake"


@Module(providers=[GreetingService], exports=[GreetingService])
class GreetingModule:
    pass


class TestApplicationTests(unittest.IsolatedAsyncioTestCase):
    async def test_test_application_can_override_class_provider(self) -> None:
        test_app = TestApplication(GreetingModule)
        test_app.override(
            GreetingService,
            Provider(provide=GreetingService, use_class=FakeGreetingService),
        )

        async with test_app as running_app:
            service = await running_app.resolve(GreetingService)
            self.assertEqual(service.greet(), "fake")
