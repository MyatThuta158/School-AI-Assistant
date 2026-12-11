from django.contrib import admin

from catalog.models import ClassTimetable, Course, Faq


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("course_name", "course_type", "course_fees")
    list_filter = ("course_type",)
    search_fields = ("course_name",)


@admin.register(Faq)
class FaqAdmin(admin.ModelAdmin):
    list_display = ("faq_question", "course")
    list_filter = ("course",)
    list_select_related = ("course",)
    search_fields = ("faq_question", "faq_answer")


@admin.register(ClassTimetable)
class ClassTimetableAdmin(admin.ModelAdmin):
    list_display = (
        "course",
        "class_timetable_date",
        "class_timetable_from",
        "class_timetable_to",
        "class_timetable_max_student",
    )
    list_filter = ("course", "class_timetable_date")
    list_select_related = ("course",)
