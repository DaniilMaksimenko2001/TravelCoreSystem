using System;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    /// <summary>
    /// Interaction logic for AddBookingPage.xaml
    /// </summary>
    public partial class AddBookingPage : Page
    {
        private const int LastStep = 8;

        private static readonly (string Title, string Description)[] StepTexts =
        {
            ("Шаг 1. Выбор тура",         "Выберите направление и даты поездки."),
            ("Шаг 2. Бронирование",       "Проверьте данные бронирования."),
            ("Шаг 3. Путешественники",    "Добавьте клиентов, которые поедут в этом туре."),
            ("Шаг 4. Отель",              "Необязательно: подберите проживание."),
            ("Шаг 5. Перелёт",            "Необязательно: подберите перелёт."),
            ("Шаг 6. Оплата",             "Создайте платёж по бронированию."),
            ("Шаг 7. Подтверждение",      "Проверьте итог бронирования."),
            ("Шаг 8. Документы",          "Документы по поездке."),
        };

        private static readonly Brush ActiveCircleBrush = Frozen(0x1E, 0x3A, 0x5F);
        private static readonly Brush IdleCircleBrush = Frozen(0xE8, 0xED, 0xF4);
        private static readonly Brush IdleTextBrush = Frozen(0x64, 0x74, 0x8B);

        private int _currentStep = 1;
        private bool _toursLoaded;
        private BookingDto? _booking;

        private async Task LoadClientsAsync()
        {
            try
            {
                var clients = await ClientsService.GetAllAsync();

                ClientBox.DisplayMemberPath = nameof(ClientDto.FullName);
                ClientBox.SelectedValuePath = nameof(ClientDto.Id);
                ClientBox.ItemsSource = clients;
            }
            catch (Exception ex)
            {
                MessageBox.Show($"Ошибка загрузки клиентов: {ex.Message}");
            }
        }
        public AddBookingPage()
        {
            InitializeComponent();
        }

        private static Brush Frozen(byte r, byte g, byte b)
        {
            var brush = new SolidColorBrush(Color.FromRgb(r, g, b));
            brush.Freeze();
            return brush;
        }

        // ───────────── Загрузка ─────────────

        private async void Page_Loaded(object sender, RoutedEventArgs e)
        {
            ShowStep(_currentStep);

            if (_toursLoaded)
                return;

            try
            {
                await LoadToursAsync();
                await LoadClientsAsync();
                _toursLoaded = true;
            }
            catch (Exception ex)
            {
                ShowError($"Не удалось загрузить данные: {ex.Message}");
            }
        }

        private async Task LoadToursAsync()
        {
            var tours = await BookingWizardService.GetToursAsync();
            DestinationBox.ItemsSource = tours;
        }

        // ───────────── Навигация ─────────────

        private async void Next_Click(object sender, RoutedEventArgs e)
        {
            HideError();
            NextButton.IsEnabled = false;   // защита от двойного клика

            try
            {
                switch (_currentStep)
                {
                    case 1:
                        if (!ValidateTourStep())
                            return;

                        PrepareBookingStep();
                        ShowStep(2);
                        break;

                    case 2:
                        if (!ValidateBookingStep())
                            return;

                        // TODO: здесь будет создание черновика брони (POST /bookings),
                        // а при возврате назад — обновление (PUT /bookings/{id}).
                        await SaveDraftAsync();

                        ShowStep(3);
                        break;

                    case LastStep:
                        NavigationService?.GoBack();
                        break;

                    default:
                        // Шаги 3–7: логика появится вместе с их панелями.
                        ShowStep(_currentStep + 1);
                        break;
                }
            }
            catch (Exception ex)
            {
                ShowError(ex.Message);
            }
            finally
            {
                NextButton.IsEnabled = true;
            }
        }

        private void Back_Click(object sender, RoutedEventArgs e)
        {
            if (_currentStep > 1)
                ShowStep(_currentStep - 1);
        }

        private void Cancel_Click(object sender, RoutedEventArgs e)
        {
            if (NavigationService?.CanGoBack == true)
                NavigationService.GoBack();
        }

        private void ShowStep(int step)
        {
            _currentStep = step;

            TourPanel.Visibility = step == 1 ? Visibility.Visible : Visibility.Collapsed;
            BookingPanel.Visibility = step == 2 ? Visibility.Visible : Visibility.Collapsed;
            PlaceholderPanel.Visibility = step >= 3 ? Visibility.Visible : Visibility.Collapsed;

            if (step >= 3)
                PlaceholderText.Text = $"{StepTexts[step - 1].Title}: раздел в разработке.";

            CurrentStepTitle.Text = StepTexts[step - 1].Title;
            CurrentStepDescription.Text = StepTexts[step - 1].Description;
            StepCounter.Text = $"Шаг {step} из {LastStep}";

            BackButton.IsEnabled = step > 1;
            NextButton.Content = step == LastStep ? "Завершить" : "Далее  →";

            HideError();
            UpdateStepper();
        }

        private void UpdateStepper()
        {
            for (int i = 1; i <= LastStep; i++)
            {
                var circle = (Border)FindName($"Step{i}Circle");
                var number = (TextBlock)circle.Child;
                var label = (TextBlock)FindName($"Step{i}Label");

                bool reached = i <= _currentStep;
                bool current = i == _currentStep;

                circle.Background = reached ? ActiveCircleBrush : IdleCircleBrush;
                number.Foreground = reached ? Brushes.White : IdleTextBrush;
                number.Text = i < _currentStep ? "✓" : i.ToString();

                label.Foreground = reached ? ActiveCircleBrush : IdleTextBrush;
                label.FontWeight = current ? FontWeights.SemiBold : FontWeights.Normal;
            }
        }

        // ───────────── Шаг 1: тур ─────────────

        private bool ValidateTourStep()
        {
            if (DestinationBox.SelectedItem == null)
            {
                ShowError("Выберите тур.");
                return false;
            }

            if (StartDatePicker.SelectedDate == null ||
                EndDatePicker.SelectedDate == null)
            {
                ShowError("Укажите даты поездки.");
                return false;
            }

            if (EndDatePicker.SelectedDate <= StartDatePicker.SelectedDate)
            {
                ShowError("Дата окончания должна быть позже даты начала.");
                return false;
            }

            return true;
        }

        // ───────────── Шаг 2: бронь ─────────────

        private void PrepareBookingStep()
        {
            if (DestinationBox.SelectedItem is BookingTourDto tour)
                SelectedTourText.Text = tour.DisplayName;

            BookingDepartureDatePicker.SelectedDate = StartDatePicker.SelectedDate;
            BookingReturnDatePicker.SelectedDate = EndDatePicker.SelectedDate;
        }

        private bool ValidateBookingStep()
        {
            if(ClientBox.SelectedItem == null)
            {
                ShowError("Выберите клиента.");
                return false;
            }
            if (BookingDepartureDatePicker.SelectedDate == null ||
                BookingReturnDatePicker.SelectedDate == null)
            {
                ShowError("Укажите даты отправления и возвращения.");
                return false;
            }

            if (BookingReturnDatePicker.SelectedDate <= BookingDepartureDatePicker.SelectedDate)
            {
                ShowError("Дата возвращения должна быть позже даты отправления.");
                return false;
            }

            return true;
        }
        private async Task SaveDraftAsync()
        {
            if(_booking != null)
            {
                return;
            }
            var tour = (BookingTourDto)DestinationBox.SelectedItem!;
            var client = (ClientDto)ClientBox.SelectedItem!;
            _booking = await BookingWizardService.CreateBookingAsync(new BookingCreateRequestDto
            {
                OrganizerClientId = client.Id,
                TourId = tour.Id,
                TravelerIds = new List<int> { client.Id },
                DepartureDate = DateOnly.FromDateTime(BookingDepartureDatePicker.SelectedDate!.Value),
                ReturnDate = DateOnly.FromDateTime(BookingReturnDatePicker.SelectedDate!.Value)
            });
        }

        // ───────────── Ошибки ─────────────

        private void ShowError(string message)
        {
            ErrorText.Text = message;
            ErrorBanner.Visibility = Visibility.Visible;
        }

        private void HideError()
        {
            ErrorBanner.Visibility = Visibility.Collapsed;
        }
    }
}