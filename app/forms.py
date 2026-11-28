from flask_wtf import FlaskForm
from wtforms import BooleanField, IntegerField, PasswordField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length, NumberRange, Optional, Regexp


class RegistrationForm(FlaskForm):
    full_name = StringField("Full name", validators=[DataRequired(), Length(min=2, max=120)])
    email = StringField("Email address", validators=[DataRequired(), Email(), Length(max=255)])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=8, max=128)])
    confirm_password = PasswordField("Confirm password", validators=[DataRequired(), EqualTo("password")])
    submit = SubmitField("Create account")


class LoginForm(FlaskForm):
    email = StringField("Email address", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    remember = BooleanField("Remember me")
    submit = SubmitField("Sign in")


class ForgotPasswordForm(FlaskForm):
    email = StringField("Email address", validators=[DataRequired(), Email()])
    submit = SubmitField("Send reset link")


class ResetPasswordForm(FlaskForm):
    password = PasswordField("New password", validators=[DataRequired(), Length(min=8, max=128)])
    confirm_password = PasswordField("Confirm new password", validators=[DataRequired(), EqualTo("password")])
    submit = SubmitField("Reset password")


class ProfileForm(FlaskForm):
    full_name = StringField("Full name", validators=[DataRequired(), Length(min=2, max=120)])
    email = StringField("Email address", validators=[DataRequired(), Email(), Length(max=255)])
    current_password = PasswordField("Current password", validators=[Optional()])
    submit = SubmitField("Save profile")


class PasswordChangeForm(FlaskForm):
    current_password = PasswordField("Current password", validators=[DataRequired()])
    new_password = PasswordField("New password", validators=[DataRequired(), Length(min=8, max=128)])
    confirm_password = PasswordField("Confirm new password", validators=[DataRequired(), EqualTo("new_password")])
    submit = SubmitField("Change password")


class SettingsForm(FlaskForm):
    theme = SelectField("Appearance", choices=[("system", "Use system setting"), ("light", "Light"), ("dark", "Dark")])
    email_notifications = BooleanField("Email me about new shared files")
    submit = SubmitField("Save preferences")


class FolderForm(FlaskForm):
    name = StringField("Folder name", validators=[DataRequired(), Length(min=1, max=120), Regexp(r"^[^/\\]+$", message="Folder names cannot contain slashes.")])
    submit = SubmitField("Create folder")


class RenameForm(FlaskForm):
    name = StringField("File name", validators=[DataRequired(), Length(min=1, max=255)])
    submit = SubmitField("Rename")


class ShareUserForm(FlaskForm):
    email = StringField("Recipient email", validators=[DataRequired(), Email(), Length(max=255)])
    permission = SelectField("Permission", choices=[("view", "View only"), ("download", "View and download")])
    expires_days = IntegerField("Expires after (days)", validators=[Optional(), NumberRange(min=0, max=365)], default=7)
    submit = SubmitField("Share with user")


class ShareLinkForm(FlaskForm):
    permission = SelectField("Permission", choices=[("view", "View only"), ("download", "View and download")])
    expires_days = IntegerField("Expires after (days, 0 = never)", validators=[Optional(), NumberRange(min=0, max=365)], default=7)
    password = PasswordField("Link password", validators=[Optional(), Length(min=6, max=128)])
    submit = SubmitField("Generate link")
